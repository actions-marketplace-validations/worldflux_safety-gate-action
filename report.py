"""Publish one checked, current-run result from the composite action."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

FIELDS = (
    "passed",
    "failure_count",
    "verdict",
    "report_sha256",
    "report_path",
    "json_path",
    "sarif_path",
    "junit_path",
    "outcome",
    "exit_code",
    "baseline_input_status",
    "candidate_input_status",
    "input_contract_sha256",
)
JSON_CHECKS = {
    "curate": "curation_sha256",
    "chunk-audit": "chunk_audit_sha256",
    "sim-check": "sim_check_sha256",
    "inspect-onnx": "file_sha256",
}
# Commands without --fail-on need a matching current verdict to allow advisory exits.
ADVISORY_EXITS = {
    ("verify-conversion", 1): {"MISMATCH"},
    ("verify-conversion", 3): {"INCOMPLETE"},
    ("accept", 1): {"REJECT"},
    ("accept", 3): {"INCOMPLETE"},
    ("accept", 4): {"REVIEW"},
    ("gate", 2): {"RELEASE_BLOCKED", "INSUFFICIENT_COVERAGE"},
    ("mod-gate", 1): {"MOC_REVIEW_REQUIRED_R1508"},
    ("mod-gate", 2): {"SUBSTANTIAL_MODIFICATION_CE_TRIGGER"},
}


def guidance(command: str, data: dict) -> str:
    """Keep annotations useful without echoing filenames or free-form input."""
    if command == "inspect-onnx":
        if data.get("tensor_issue_count"):
            return "Review malformed tensor storage, dtype and dimension findings in the ONNX receipt."
        return "Inspect non-finite weights and verify any external tensor data before loading the checkpoint."
    if command == "sim-check":
        codes = sorted(
            {
                item["code"]
                for item in data["findings"]
                if item["severity"] == "ERROR"
                and re.fullmatch(r"SR[0-9]+", item["code"])
            }
        )
        return f"Review simulation and deployment settings for {', '.join(codes) or 'the flagged checks'}."
    if command == "curate":
        if data.get("verdict") == "REVIEW":
            return "Review the dataset warnings before training. No episodes were quarantined."
        episodes = [str(int(i)) for i in data["quarantine_episode_indices"][:5]]
        if episodes:
            return f"Review flagged episodes before training, starting with {', '.join(episodes)}."
        return "Review action and state variation, calibration and dataset findings before training."
    if data.get("integrity_issues"):
        issue = data["integrity_issues"][0]
        return f"Check episode {int(issue['episode_index'])} at input row {int(issue['frame_index_in_audit'])} for incomplete action data."
    if data["boundary_spikes"]:
        peak = data["boundary_spikes"][0]
        return f"Inspect the largest action jump in episode {int(peak['episode_index'])} at frame {int(peak['step'])}."
    return f"Check the control rate and timing. Found {int(data['stall_count'])} stalls and {int(data['stale_repeat_runs'])} stale runs."


def json_result(command: str, code: int, path: Path) -> tuple[dict[str, str], int]:
    if code not in (0, 1) and not (command == "inspect-onnx" and code == 2):
        raise ValueError("command did not finish")
    if command == "inspect-onnx":
        if code not in (0, 2):
            raise ValueError("command did not finish")
        onnx_fail_on = os.environ.get("WF_ONNX_FAIL_ON", "none")
        if code == 2 and onnx_fail_on not in ("nan-weights", "any-issue"):
            raise ValueError("unexpected rc=2 for inspect-onnx under active fail-on contract")
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise TypeError("expected a JSON object")

    digest = data[JSON_CHECKS[command]]
    count = code
    verdict = "FAIL" if code else "PASS"
    if command == "inspect-onnx":
        required_keys = (
            "nan_inf_weight_count",
            "tensor_issue_count",
            "has_external_data",
            "external_data_missing",
            "numeric_coverage",
        )
        if any(k not in data for k in required_keys):
            raise ValueError("incomplete ONNX receipt")
        expected_sha = os.environ.get("WF_EXPECTED_FILE_SHA256", "").strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha) or str(digest).lower() != expected_sha:
            raise ValueError("ONNX receipt digest missing or does not match target file")
        invalid = data["nan_inf_weight_count"]
        storage = data["tensor_issue_count"]
        if any(type(n) is not int or n < 0 for n in (invalid, storage)):
            raise ValueError("invalid ONNX issue counts")
        has_ext = data["has_external_data"]
        ext_miss = data["external_data_missing"]
        if type(has_ext) is not bool or type(ext_miss) is not bool:
            raise ValueError("invalid external data flags")
        if "external_data_present" in data and (
            type(data["external_data_present"]) is not bool or data["external_data_present"] != has_ext
        ):
            raise ValueError("contradictory external_data_present flag")
        if ext_miss and not has_ext:
            raise ValueError("external_data_missing without has_external_data")
        if "external_data_verified" in data and type(data["external_data_verified"]) is not bool:
            raise ValueError("invalid external_data_verified flag")
        if data.get("external_data_verified") is True and not has_ext:
            raise ValueError("external_data_verified without has_external_data")
        if ext_miss and data.get("external_data_verified") is True:
            raise ValueError("external_data_missing cannot be true with external_data_verified=true")
        if onnx_fail_on not in ("none", "nan-weights", "any-issue"):
            raise ValueError("unsupported WF_ONNX_FAIL_ON value")
        if data["numeric_coverage"] not in ("COMPLETE", "INCOMPLETE"):
            raise ValueError("invalid numeric_coverage value")
        external = ext_miss or (has_ext and data.get("external_data_verified") is not True)
        if (external or storage > 0) and data["numeric_coverage"] != "INCOMPLETE":
            raise ValueError("inconsistent numeric_coverage for external/storage issue")
        if not (external or storage > 0) and data["numeric_coverage"] != "COMPLETE":
            raise ValueError("inconsistent numeric_coverage for clean external/storage state")
        count = invalid + int(external) + storage
        if onnx_fail_on == "nan-weights":
            expected_rc = 2 if (invalid > 0 or data["numeric_coverage"] != "COMPLETE") else 0
            if code != expected_rc:
                raise ValueError("exit code mismatch under nan-weights contract")
        elif onnx_fail_on == "any-issue":
            expected_rc = 2 if (invalid > 0 or has_ext or data["numeric_coverage"] != "COMPLETE") else 0
            if code != expected_rc:
                raise ValueError("exit code mismatch under any-issue contract")
        verdict = "INSPECTED"
        if invalid:
            verdict = "FAIL_NAN_WEIGHTS"
        elif external:
            verdict = "FAIL_EXTERNAL_DATA"
        elif storage:
            verdict = "FAIL_TENSOR_STORAGE"
        elif onnx_fail_on == "any-issue" and has_ext and code == 2:
            count = 1
            verdict = "FAIL_EXTERNAL_DATA"
        code = 2 if count else 0
    elif command == "sim-check":
        count = int(data["error_count"])
        if data["passed"] is not (code == 0) or bool(count) != bool(code):
            raise ValueError("inconsistent simulation result")
    elif data["present"] is not True:
        raise ValueError("no usable actions")
    elif data["coverage"]["status"] != "complete":
        verdict, count, code = "INSUFFICIENT_COVERAGE", 1, 2
    elif command == "chunk-audit":
        if data["passed"] is not (code == 0):
            raise ValueError("inconsistent action result")
        count = (
            data["boundary_spike_count"]
            + data["stall_count"]
            + data["stale_repeat_runs"]
            + int(data["escalation_detected"])
            + int(data.get("integrity_issue_count", 0))
        )
        if code:
            count = max(1, count)
    else:
        # The 2.6.0 wheel supplies only the exit code. Newer receipts also
        # distinguish retained episodes that need review from quarantines.
        verdict = data.get("verdict", verdict)
        if verdict == "REVIEW":
            if code != int(os.environ.get("WF_FAIL_ON") == "review"):
                raise ValueError("inconsistent review status")
            count = 0
        elif verdict == "FAIL" and code:
            count = max(1, len(data["quarantine_episode_indices"]))
        elif verdict != "PASS" or code:
            raise ValueError("inconsistent curation result")

    return {
        "guidance": guidance(command, data)
        if (code or verdict == "REVIEW") and verdict != "INSUFFICIENT_COVERAGE"
        else "",
        "passed": "false" if code else "true",
        "failure_count": str(count),
        "verdict": verdict,
        "report_sha256": digest,
        "json_path": os.environ.get("WF_JSON", ""),
    }, code


def evaluate(command: str, code: int, path: Path) -> tuple[dict[str, str], int]:
    if command in JSON_CHECKS:
        result, code = json_result(command, code, path)
    else:
        result = dict(
            line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines()
        )
    if (
        result["passed"] not in {"true", "false"}
        or not re.fullmatch(r"[A-Z0-9_]+", result["verdict"])
        or not re.fullmatch(r"[0-9]+", result["failure_count"])
        or not re.fullmatch(r"[0-9a-f]{64}", result["report_sha256"])
    ):
        raise ValueError("invalid or missing result fields")
    if command == "lineage":
        verdict = result["verdict"]
        pin = os.environ.get("WF_PIN", "")
        if (not re.fullmatch(r"[0-9a-f]{64}", pin)
                or {"VERIFIED": 0, "BROKEN": 1, "INCOMPLETE": 3}.get(verdict) != code
                or result["passed"] != ("true" if code == 0 else "false")
                or result["failure_count"] != ("0" if code == 0 else "1")
                or (code == 0 and result.get("lineage_sha256") != pin)
                or os.environ.get("WF_FAIL_ON", "") not in ("", "not-verified")):
            raise ValueError("inconsistent lineage evidence")
    if command in ("accept", "verify-conversion"):
        expected = ({"ACCEPT": 0, "REJECT": 1, "INCOMPLETE": 3, "REVIEW": 4}
                    if command == "accept" else {"MATCH": 0, "MISMATCH": 1, "INCOMPLETE": 3})
        if (expected.get(result["verdict"]) != code
                or (result["passed"] == "true") != (code == 0)
                or (int(result["failure_count"]) == 0) != (code == 0)):
            raise ValueError("inconsistent " + command + " receipt")
    if command == "diff" and os.environ.get("WF_INPUT_CONTRACT"):
        statuses = {result["baseline_input_status"], result["candidate_input_status"]}
        if not statuses <= {"PASS", "FAIL", "INDETERMINATE"} or not re.fullmatch(
            r"[0-9a-f]{64}", result["input_contract_sha256"]
        ):
            raise ValueError("missing or invalid input contract evidence")
        if statuses != {"PASS"}:
            strict = (os.environ.get("WF_FAIL_ON") or "regression-or-incomparable") == "regression-or-incomparable"
            if (result["verdict"], result["passed"], code) != ("INCOMPARABLE", "false", 3 if strict else 0):
                raise ValueError("inconsistent input contract result")
    if code and result["passed"] == "true":
        raise ValueError("command failed after reporting a pass")
    result["outcome"] = "pass" if result["passed"] == "true" else "finding"
    if result["verdict"] == "REVIEW":
        result["outcome"] = "review"
    if result["verdict"] in {"INSUFFICIENT_COVERAGE", "INCOMPARABLE", "PARTIAL_CLEAN_INCOMPLETE_COVERAGE"}:
        result["outcome"] = "incomplete"
    if command in ("accept", "verify-conversion", "lineage") and result["verdict"] == "INCOMPLETE":
        result["outcome"] = "incomplete"
    if os.environ.get("WF_FAIL_ON") == "none" and code:
        if command not in JSON_CHECKS and result["verdict"] not in ADVISORY_EXITS.get(
            (command, code), set()
        ):
            raise ValueError("unexpected nonzero exit in advisory mode")
        code = 0
    return result, code


def publish(command: str, code: int, path: Path) -> int:
    try:
        result, status = evaluate(command, code, path)
    except (ValueError, KeyError, OSError, TypeError, OverflowError, IndexError):
        result = {
            "passed": "false",
            "failure_count": "1",
            "verdict": "FAIL_CLI_ERROR",
            "outcome": "error",
        }
        status = code or 2
    result["exit_code"] = str(code)
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a", encoding="utf-8", newline="\n") as stream:
            for key in FIELDS:
                value = result.get(key, "").replace("\r", " ").replace("\n", " ")
                print(f"{key}={value}", file=stream)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if result["outcome"] == "error":
        note = "No valid evaluation was produced. Check the command diagnostics, input paths and options."
    elif result["outcome"] == "incomplete":
        note = "Review input coverage and comparability before relying on this result."
    else:
        tip = (
            result.get("guidance")
            or "See the check output or JSON receipt for details."
        )
        note = f"Reported failures: {result['failure_count']}. {tip}"
    if result["outcome"] != "pass":
        level = "error" if status else "warning"
        print(f"::{level}::WorldFlux {command} — {result['verdict']}. {note}")
    if (
        summary
        and os.environ.get("WF_GH_SUMMARY") == "true"
        and (command in JSON_CHECKS or result["outcome"] == "error")
    ):
        with Path(summary).open("a", encoding="utf-8", newline="\n") as stream:
            print(
                f"## WorldFlux {command}\n\n**{result['verdict']}** · {note}\n",
                file=stream,
            )
            if result.get("report_sha256"):
                print(f"SHA-256: `{result['report_sha256']}`\n", file=stream)
    return status


if __name__ == "__main__":
    raise SystemExit(publish(sys.argv[1], int(sys.argv[2]), Path(sys.argv[3])))
