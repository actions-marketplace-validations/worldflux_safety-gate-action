"""Unit tests for safety-gate-action report.py decoupled exit-code handling."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

REPORT_PY = Path(__file__).resolve().parent.parent / "report.py"
VALID_SHA = "a" * 64


def _run_report(
    cmd: str,
    code: int,
    payload_path: Path,
    tmp_path: Path,
    *,
    fail_on: str = "",
    expected_sha: str | None = VALID_SHA,
) -> tuple[int, dict[str, str], str]:
    gh_out = tmp_path / "gh_output.txt"
    gh_sum = tmp_path / "gh_summary.md"
    env = os.environ.copy()
    env["GITHUB_OUTPUT"] = str(gh_out)
    env["GITHUB_STEP_SUMMARY"] = str(gh_sum)
    env["WF_GH_SUMMARY"] = "true"
    if fail_on:
        env["WF_ONNX_FAIL_ON"] = fail_on
    else:
        env.pop("WF_ONNX_FAIL_ON", None)
    if expected_sha is not None:
        env["WF_EXPECTED_FILE_SHA256"] = expected_sha
    else:
        env.pop("WF_EXPECTED_FILE_SHA256", None)
    proc = subprocess.run(
        [sys.executable, str(REPORT_PY), cmd, str(code), str(payload_path)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    kv = {}
    if gh_out.exists():
        for line in gh_out.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                kv[k] = v
    return proc.returncode, kv, proc.stdout


def test_inspect_onnx_clean_rc0(tmp_path: Path) -> None:
    p = tmp_path / "ok.json"
    p.write_text(json.dumps({
        "file_sha256": VALID_SHA,
        "nan_inf_weight_count": 0,
        "tensor_issue_count": 0,
        "has_external_data": False,
        "external_data_missing": False,
        "numeric_coverage": "COMPLETE",
    }))
    rc, kv, _ = _run_report("inspect-onnx", 0, p, tmp_path)
    assert rc == 0
    assert kv["verdict"] == "INSPECTED"
    assert kv["outcome"] == "pass"
    assert kv["passed"] == "true"


def test_inspect_onnx_nan_rc0_legacy_contract(tmp_path: Path) -> None:
    p = tmp_path / "nan0.json"
    p.write_text(json.dumps({
        "file_sha256": VALID_SHA,
        "nan_inf_weight_count": 1,
        "tensor_issue_count": 0,
        "has_external_data": False,
        "external_data_missing": False,
        "numeric_coverage": "COMPLETE",
    }))
    rc, kv, _ = _run_report("inspect-onnx", 0, p, tmp_path)
    assert rc == 2
    assert kv["verdict"] == "FAIL_NAN_WEIGHTS"
    assert kv["outcome"] == "finding"
    assert kv["failure_count"] == "1"


def test_inspect_onnx_nan_rc2_direct_contract(tmp_path: Path) -> None:
    p = tmp_path / "nan2.json"
    p.write_text(json.dumps({
        "file_sha256": VALID_SHA,
        "nan_inf_weight_count": 2,
        "tensor_issue_count": 0,
        "has_external_data": False,
        "external_data_missing": False,
        "numeric_coverage": "COMPLETE",
    }))
    # Default contract (no WF_FAIL_ON) MUST treat rc=2 as FAIL_CLI_ERROR.
    rc_def, kv_def, _ = _run_report("inspect-onnx", 2, p, tmp_path)
    assert rc_def == 2
    assert kv_def["verdict"] == "FAIL_CLI_ERROR"
    assert kv_def["outcome"] == "error"
    # Explicit WF_FAIL_ON=nan-weights accepts valid complete finding receipt.
    rc, kv, _ = _run_report("inspect-onnx", 2, p, tmp_path, fail_on="nan-weights")
    assert rc == 2
    assert kv["verdict"] == "FAIL_NAN_WEIGHTS"
    assert kv["outcome"] == "finding"
    assert kv["failure_count"] == "2"


def test_inspect_onnx_rc2_incomplete_receipt_is_cli_error(tmp_path: Path) -> None:
    p = tmp_path / "inc2.json"
    p.write_text(json.dumps({
        "file_sha256": VALID_SHA,
        "nan_inf_weight_count": 1,
        "has_external_data": False,
        "external_data_missing": False,
    }))
    rc, kv, _ = _run_report("inspect-onnx", 2, p, tmp_path, fail_on="nan-weights")
    assert rc == 2
    assert kv["verdict"] == "FAIL_CLI_ERROR"
    assert kv["outcome"] == "error"


def test_inspect_onnx_rc2_without_finding_is_cli_error(tmp_path: Path) -> None:
    p = tmp_path / "clean2.json"
    p.write_text(json.dumps({
        "file_sha256": VALID_SHA,
        "nan_inf_weight_count": 0,
        "tensor_issue_count": 0,
        "has_external_data": False,
        "external_data_missing": False,
        "numeric_coverage": "COMPLETE",
    }))
    rc, kv, _ = _run_report("inspect-onnx", 2, p, tmp_path, fail_on="any-issue")
    assert rc == 2
    assert kv["verdict"] == "FAIL_CLI_ERROR"
    assert kv["outcome"] == "error"


def test_inspect_onnx_rc2_missing_file_is_cli_error(tmp_path: Path) -> None:
    rc, kv, _ = _run_report("inspect-onnx", 2, tmp_path / "nope.json", tmp_path, fail_on="nan-weights")
    assert rc == 2
    assert kv["verdict"] == "FAIL_CLI_ERROR"
    assert kv["outcome"] == "error"


def test_inspect_onnx_missing_or_mismatched_expected_sha_rejected(tmp_path: Path) -> None:
    p = tmp_path / "ok.json"
    p.write_text(json.dumps({
        "file_sha256": VALID_SHA,
        "nan_inf_weight_count": 0,
        "tensor_issue_count": 0,
        "has_external_data": False,
        "external_data_missing": False,
        "numeric_coverage": "COMPLETE",
    }))
    rc_miss, kv_miss, _ = _run_report("inspect-onnx", 0, p, tmp_path, expected_sha=None)
    assert rc_miss == 2 and kv_miss["verdict"] == "FAIL_CLI_ERROR"
    rc_bad, kv_bad, _ = _run_report("inspect-onnx", 0, p, tmp_path, expected_sha="b" * 64)
    assert rc_bad == 2 and kv_bad["verdict"] == "FAIL_CLI_ERROR"


def test_inspect_onnx_contradictory_external_flags_rejected(tmp_path: Path) -> None:
    p = tmp_path / "bad_ext.json"
    p.write_text(json.dumps({
        "file_sha256": VALID_SHA,
        "nan_inf_weight_count": 0,
        "tensor_issue_count": 0,
        "has_external_data": False,
        "external_data_present": True,
        "external_data_missing": False,
        "numeric_coverage": "COMPLETE",
    }))
    rc, kv, _ = _run_report("inspect-onnx", 0, p, tmp_path)
    assert rc == 2 and kv["verdict"] == "FAIL_CLI_ERROR"


def test_inspect_onnx_any_issue_verified_external_data_rc2(tmp_path: Path) -> None:
    p = tmp_path / "ext_ver.json"
    p.write_text(json.dumps({
        "file_sha256": VALID_SHA,
        "nan_inf_weight_count": 0,
        "tensor_issue_count": 0,
        "has_external_data": True,
        "external_data_verified": True,
        "external_data_missing": False,
        "numeric_coverage": "COMPLETE",
    }))
    rc, kv, _ = _run_report("inspect-onnx", 2, p, tmp_path, fail_on="any-issue")
    assert rc == 2
    assert kv["verdict"] == "FAIL_EXTERNAL_DATA"
    assert kv["outcome"] == "finding"


def test_inspect_onnx_missing_and_verified_rejected(tmp_path: Path) -> None:
    p = tmp_path / "mv.json"
    p.write_text(json.dumps({
        "file_sha256": VALID_SHA,
        "nan_inf_weight_count": 0,
        "tensor_issue_count": 0,
        "has_external_data": True,
        "external_data_verified": True,
        "external_data_missing": True,
        "numeric_coverage": "INCOMPLETE",
    }))
    rc, kv, _ = _run_report("inspect-onnx", 2, p, tmp_path, fail_on="any-issue")
    assert rc == 2 and kv["verdict"] == "FAIL_CLI_ERROR"


def test_inspect_onnx_any_issue_nan_rc0_rejected(tmp_path: Path) -> None:
    p = tmp_path / "nan0_any.json"
    p.write_text(json.dumps({
        "file_sha256": VALID_SHA,
        "nan_inf_weight_count": 1,
        "tensor_issue_count": 0,
        "has_external_data": False,
        "external_data_missing": False,
        "numeric_coverage": "COMPLETE",
    }))
    rc, kv, _ = _run_report("inspect-onnx", 0, p, tmp_path, fail_on="any-issue")
    assert rc == 2 and kv["verdict"] == "FAIL_CLI_ERROR"


def test_action_yml_embedded_onnx_sha_executes_cleanly(tmp_path: Path) -> None:
    import hashlib
    import yaml

    action_yml = Path(__file__).resolve().parent.parent / "action.yml"
    doc = yaml.safe_load(action_yml.read_text(encoding="utf-8"))
    run_scripts = [s["run"] for s in doc["runs"]["steps"] if "run" in s]
    target_script = next(s for s in run_scripts if 'onnx_sha="$(' in s)
    start = target_script.index('onnx_sha="$(')
    end = target_script.index('"$cand")"', start) + len('"$cand")"')
    snippet = target_script[start:end] + '\nprintf "%s" "$onnx_sha"\n'

    model = tmp_path / "m.onnx"
    data = b"worldflux-test-onnx-bytes"
    model.write_bytes(data)
    expected = hashlib.sha256(data).hexdigest()
    p_ok = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", snippet],
        env={**os.environ, "cand": str(model)},
        capture_output=True,
        text=True,
        check=True,
    )
    assert p_ok.stdout == expected

    sym = tmp_path / "sym.onnx"
    sym.symlink_to(model)
    p_sym = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", snippet],
        env={**os.environ, "cand": str(sym)},
        capture_output=True,
        text=True,
        check=True,
    )
    assert p_sym.stdout == ""

    p_miss = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", snippet],
        env={**os.environ, "cand": str(tmp_path / "missing.onnx")},
        capture_output=True,
        text=True,
        check=True,
    )
    assert p_miss.stdout == ""


def test_diff_contract_requires_current_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("WF_INPUT_CONTRACT", "policy.json")
    monkeypatch.setenv("WF_FAIL_ON", "regression-or-incomparable")
    receipt = tmp_path / "outputs"
    header = f"passed=false\nfailure_count=0\nverdict=INCOMPARABLE\nreport_sha256={VALID_SHA}\n"
    statuses = (
        "baseline_input_status=PASS\ncandidate_input_status=FAIL\n"
        f"input_contract_sha256={VALID_SHA}\n"
    )
    for code, evidence, expected in [
        (3, "", "error"),
        (3, statuses, "incomplete"),
        (3, statuses.replace("status=FAIL", "status=INDETERMINATE"), "incomplete"),
        (0, statuses, "error"),
    ]:
        receipt.write_text(header + evidence, encoding="utf-8")
        status, result, _ = _run_report("diff", code, receipt, tmp_path)
        assert status != 0
        assert result["outcome"] == expected
        if expected == "incomplete":
            assert result["baseline_input_status"] == "PASS"
            assert "candidate_input_status=" + result["candidate_input_status"] in evidence
            assert result["input_contract_sha256"] == VALID_SHA
    for policy in ("none", "regression"):
        monkeypatch.setenv("WF_FAIL_ON", policy)
        status, result, _ = _run_report("diff", 0, receipt, tmp_path)
        assert status == 0
        assert result["outcome"] == "incomplete"
        assert result["passed"] == "false"
    monkeypatch.delenv("WF_FAIL_ON")
    status, result, _ = _run_report("diff", 3, receipt, tmp_path)
    assert status == 3 and result["outcome"] == "incomplete"


def test_contract_install_preflight(tmp_path):
    import yaml

    doc = yaml.safe_load((REPORT_PY.parent / "action.yml").read_text(encoding="utf-8"))
    script = doc["runs"]["steps"][1]["run"]
    for binary, path, mode, offline, expected in [
        ("3.7.1", "", "diff", "true", 0),
        ("4.0.0", "input.json", "diff", "true", 2),
        ("3.8.0", "input.json", "diff", "false", 0),
        ("3.7.1", "input.json", "diff", "true", 2),
        ("3.7.1", "input.json", "diff", "false", 2),
        ("3.8.0", "input.json", "diff", "true", 0),
        ("3.8.0", "  ", "diff", "true", 2),
        ("3.8.0", "in\nput", "diff", "true", 2),
        ("3.8.0", "input.json", "audit", "true", 2),
    ]:
        # Simulate a stale executable even after a successful online install.
        env = dict(os.environ, GITHUB_ACTION_PATH=str(REPORT_PY.parent), WF_MODE=mode, WF_INPUT_CONTRACT=path, WF_OFFLINE=offline,
                   WF_WHEELHOUSE_DIR="", WF_INSTALL_ZSTD="false", WF_INSTALL_LZ4="false",
                   WF_INSTALL_PARQUET="false", WF_ACTION_PATH=str(tmp_path), BINARY=binary)
        proc = subprocess.run(["bash", "-c", 'wflux(){ echo "wflux $BINARY"; }\npython(){ echo "$@"; }\n'+script],
                              env=env, capture_output=True, text=True)
        assert proc.returncode == expected, (proc.stdout, proc.stderr)
        if offline == "false":
            assert "worldflux-cli>=3.8.0,<4.0.0" in proc.stdout


def test_delivery_verdict_requires_consistent_evidence(tmp_path, monkeypatch):
    receipt = tmp_path / "output"
    monkeypatch.setenv("WF_FAIL_ON", "none")
    for code, verdict, outcome in [(0, "ACCEPT", "pass"), (1, "REJECT", "finding"),
                                    (3, "INCOMPLETE", "incomplete"), (4, "REVIEW", "review")]:
        passed = "false" if code else "true"
        receipt.write_text(
            f"passed={passed}\nfailure_count={int(code != 0)}\nverdict={verdict}\nreport_sha256={VALID_SHA}\n",
            encoding="utf-8",
        )
        rc, result, _ = _run_report("accept", code, receipt, tmp_path)
        assert rc == 0 and result["outcome"] == outcome and result["passed"] == passed
        assert result["exit_code"] == str(code)
        rc, result, _ = _run_report("accept", 2, receipt, tmp_path)
        assert rc != 0 and result["outcome"] == "error" and result["report_sha256"] == ""


def test_conversion_verdict_requires_consistent_evidence(tmp_path, monkeypatch):
    receipt = tmp_path / "output"
    monkeypatch.setenv("WF_FAIL_ON", "none")
    for code, verdict, outcome in [(0, "MATCH", "pass"), (1, "MISMATCH", "finding"),
                                    (3, "INCOMPLETE", "incomplete")]:
        passed = "false" if code else "true"
        receipt.write_text(
            f"passed={passed}\nfailure_count={int(code != 0)}\nverdict={verdict}\nreport_sha256={VALID_SHA}\n",
            encoding="utf-8",
        )
        rc, result, _ = _run_report("verify-conversion", code, receipt, tmp_path)
        assert rc == 0 and result["outcome"] == outcome and result["passed"] == passed
        assert result["exit_code"] == str(code)
        rc, result, _ = _run_report("verify-conversion", 2, receipt, tmp_path)
        assert rc != 0 and result["outcome"] == "error" and result["report_sha256"] == ""
        valid = receipt.read_text(encoding="utf-8")
        for other in {0, 1, 3, 4} - {code}:
            rc, result, _ = _run_report("verify-conversion", other, receipt, tmp_path)
            assert rc != 0 and result["outcome"] == "error"
        for field, value in [("passed", "true" if code else "false"),
                             ("failure_count", int(code == 0)), ("report_sha256", "bad")]:
            lines = [line if not line.startswith(field + "=") else f"{field}={value}"
                     for line in valid.splitlines()]
            receipt.write_text("\n".join(lines) + "\n", encoding="utf-8")
            rc, result, _ = _run_report("verify-conversion", code, receipt, tmp_path)
            assert rc != 0 and result["outcome"] == "error" and not result["report_sha256"]


def test_conversion_install_preflight(tmp_path):
    import yaml

    doc = yaml.safe_load((REPORT_PY.parent / "action.yml").read_text(encoding="utf-8"))
    script = next(s["run"] for s in doc["runs"]["steps"]
                  if s.get("name") == "Install worldflux-cli (wflux)")
    base = dict(PATH=os.environ["PATH"], GITHUB_ACTION_PATH=str(REPORT_PY.parent), WF_MODE="verify-conversion", WF_CONVERSION="plan.json",
                WF_INPUT_CONTRACT="", WF_OFFLINE="true", WF_WHEELHOUSE_DIR="",
                WF_INSTALL_ZSTD="false", WF_INSTALL_LZ4="false", WF_INSTALL_PARQUET="false",
                WF_ACTION_PATH=str(tmp_path), BINARY="3.10.0", WF_BASELINE="a", WF_CANDIDATE="b")
    stub = """wflux(){ echo "wflux $BINARY"; }
python(){ echo "$@"; return "${PROBE:-0}"; }
"""
    for options, expected in [
        (dict(BINARY="3.9.0"), 2), ({}, 0), (dict(BINARY="4.0.0"), 2),
        (dict(WF_CONVERSION=" "), 2), (dict(WF_CONVERSION="x\ny"), 2),
        (dict(WF_MODE="audit"), 2), (dict(WF_MODE="diff", WF_CONVERSION="", WF_ACCEPTANCE="a"), 2),
        (dict(WF_BASELINE="  "), 2), (dict(WF_CANDIDATE=""), 2), (dict(WF_ACCEPTANCE=" "), 2),
        (dict(WF_INSTALL_VIDEO="yes"), 2), (dict(WF_INSTALL_VIDEO="true"), 0),
        (dict(WF_INSTALL_VIDEO="true", PROBE="1"), 2),
        (dict(WF_INSTALL_VIDEO="true", WF_OFFLINE="false"), 0),
        (dict(WF_INSTALL_VIDEO="false", WF_OFFLINE="false"), 0),
        (dict(WF_INSTALL_VIDEO="", WF_OFFLINE="false"), 0),
        (dict(WF_OFFLINE="false"), 0),
    ]:
        proc = subprocess.run(["bash", "-c", stub + script], env={**base, **options},
                              capture_output=True, text=True)
        assert proc.returncode == expected, (options, proc.stdout, proc.stderr)
        if options.get("WF_OFFLINE") == "false":
            assert ("av>=14,<20" in proc.stdout) == (options.get("WF_INSTALL_VIDEO") == "true")
            assert "worldflux-cli>=3.10.0,<4.0.0" in proc.stdout


def test_lineage_pinned_only(tmp_path, monkeypatch):
    receipt = tmp_path / "fields"
    monkeypatch.setenv("WF_PIN", VALID_SHA)
    for code, verdict in [(0, "VERIFIED"), (1, "BROKEN"), (3, "INCOMPLETE")]:
        valid = dict(verdict=verdict, failure_count=str(int(code != 0)),
                     passed="false" if code else "true", report_sha256="b"*64,
                     lineage_sha256=VALID_SHA if not code else "")
        for patch in [{}, {"verdict":"RECORDED"}, {"failure_count":"2"}, {"report_sha256":"bad"},
                      {"passed":"true" if code else "false"}] + ([] if code else [{"lineage_sha256":"c"*64}]):
            receipt.write_text("".join(f"{k}={v}\n" for k,v in {**valid,**patch}.items()), encoding="utf8")
            for policy in ["", "not-verified", "none"]:
                monkeypatch.setenv("WF_FAIL_ON", policy)
                rc, out, _ = _run_report("lineage", code, receipt, tmp_path)
                if patch or policy == "none":
                    assert rc and out["outcome"] == "error" and not out["report_sha256"]
                else:
                    assert rc == code and out["outcome"] == {0:"pass",1:"finding",3:"incomplete"}[code]


def test_lineage_install(tmp_path):
    import yaml

    doc = yaml.safe_load((REPORT_PY.parent / "action.yml").read_text(encoding="utf-8"))
    script = next(s["run"] for s in doc["runs"]["steps"] if s.get("name") == "Install worldflux-cli (wflux)")
    base = dict(PATH=os.environ["PATH"], GITHUB_ACTION_PATH=str(REPORT_PY.parent), WF_MODE="lineage", WF_EVIDENCE="receipts", WF_PIN=VALID_SHA,
                WF_INPUT_CONTRACT="", WF_OFFLINE="true", WF_WHEELHOUSE_DIR="", WF_INSTALL_ZSTD="false",
                WF_INSTALL_LZ4="false", WF_INSTALL_PARQUET="false", WF_ACTION_PATH=str(tmp_path),
                WF_CANDIDATE="data", BINARY="3.11.0")
    stub = 'wflux(){ echo "wflux $BINARY"; }\npython(){ echo "$@"; }\n'
    for case, expected in [
        ({}, 0), (dict(BINARY="3.10.0"), 2), (dict(BINARY="4.0.0"), 2), (dict(BINARY="3.20.0"), 0),
        (dict(WF_EVIDENCE=""), 2), (dict(WF_MODE="accept"), 2), (dict(WF_FAIL_ON="none"), 2),
        (dict(WF_PIN=""), 2), (dict(WF_PIN="x"*64), 2), (dict(WF_BASELINE="\na"), 2),
        (dict(WF_OFFLINE="false"), 0),
    ]:
        proc = subprocess.run(["bash", "-c", stub + script], env={**base, **case}, capture_output=True, text=True)
        assert proc.returncode == expected, (case, proc.stdout, proc.stderr)
        if case.get("WF_OFFLINE") == "false":
            assert "worldflux-cli>=3.11.0,<4.0.0" in proc.stdout
        if expected == 2:
            message = {
                "WF_EVIDENCE": "single-line paths", "WF_BASELINE": "single-line paths",
                "WF_MODE": "require mode=lineage", "WF_FAIL_ON": "only supports fail-on",
                "WF_PIN": "trusted lowercase",
            }.get(next(iter(case)), "stable WorldFlux" if case.get("BINARY") == "4.0.0" else ">=3.11.0")
            assert message in proc.stdout + proc.stderr


def test_lineage_physical_scratch(tmp_path):
    """Exercise the complete public run-gate step with a deterministic CLI stub."""
    import yaml

    doc = yaml.safe_load((REPORT_PY.parent / "action.yml").read_text(encoding="utf-8"))
    step = next(s for s in doc["runs"]["steps"] if s.get("id") == "run-gate")
    values = {k: str(field.get("default") or "") for k, field in doc["inputs"].items()}
    values.update({"mode": "lineage", "candidate": "lot", "lineage-evidence": "evidence",
                   "lineage-sha256": VALID_SHA})
    env = {k: v for k, v in os.environ.items() if not k.startswith(("WF_", "GITHUB_"))}
    for key, expression in step["env"].items():
        if isinstance(expression, str) and expression.startswith("${{ inputs.") and expression.endswith(" }}"):
            name = expression.removeprefix("${{ inputs.").removesuffix(" }}")
            env[key] = values[name]
        else:
            env[key] = str(expression)
    env.update(GITHUB_ACTION_PATH=REPORT_PY.parent.as_posix(), GITHUB_OUTPUT="result")
    root = tmp_path / "physical space"
    scratch = root / "sub"
    scratch.mkdir(parents=True)
    alias = tmp_path / "alias"
    bash = "bash"
    if sys.platform == "win32":
        import _winapi
        import shutil

        git = shutil.which("git")
        candidates = [Path(os.environ["GIT_BASH"])] if os.environ.get("GIT_BASH") else []
        if git:
            candidates.append(Path(git).resolve().parents[1] / "bin/bash.exe")
        if "LOCALAPPDATA" in os.environ:
            candidates.append(Path(os.environ["LOCALAPPDATA"]) / "Programs/Git/bin/bash.exe")
        candidates.append(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe")
        assert any(x.is_file() for x in candidates), "Install Git Bash or set GIT_BASH"
        bash = str(next(x for x in candidates if x.is_file()))
        _winapi.CreateJunction(str(root), str(alias))
    else:
        alias.symlink_to(root, target_is_directory=True)
    stub = """
wflux(){
  echo "WFLUX_STUB_CALLED"
  local expected
  expected="$(CDPATH= cd -- "$EXPECTED" && pwd -P)" || return 99
  test "$(dirname "$GITHUB_OUTPUT")" = "$expected" || return 99
  printf '%s\\n' passed=true failure_count=0 verdict=VERIFIED "lineage_sha256=$WF_PIN" "report_sha256=$WF_PIN" > "$GITHUB_OUTPUT"
}
"""
    try:
        (tmp_path / "run.sh").write_text(stub + step["run"], encoding="utf8", newline="\n")
        for directory, expected in [(alias / "sub", 0), (alias, 0), (alias / "missing", 2)]:
            out = tmp_path / "result"
            out.unlink(missing_ok=True)
            env.update(TMPDIR=directory.as_posix(), EXPECTED=directory.resolve().as_posix())
            proc = subprocess.run([bash, "--noprofile", "--norc", "run.sh"],
                                  cwd=tmp_path, env=env, capture_output=True, encoding="utf-8", errors="replace")
            assert proc.returncode == expected, (proc.stdout, proc.stderr)
            assert ("WFLUX_STUB_CALLED" in proc.stdout) == (expected == 0)
            fields = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
            assert fields["verdict"] == ("VERIFIED" if not expected else "FAIL_CLI_ERROR")
            assert not list(root.rglob("worldflux.*"))
    finally:
        if sys.platform == "win32":
            alias.rmdir()
        else:
            alias.unlink()


def _lineage_release_fingerprint(root):
    """Cover shared setup, runner, lineage case and epilogue. The ONNX branches differ."""
    import hashlib
    import yaml

    doc = yaml.safe_load((root / "action.yml").read_text(encoding="utf-8"))
    gate = next(step for step in doc["runs"]["steps"] if step.get("id") == "run-gate")
    run = gate["run"]
    dispatch = 'case "$WF_MODE" in'
    start = run.index("  lineage)")
    shared = [gate["env"], run[:run.index(dispatch) + len(dispatch)],
              run[start:run.index(";;", start) + 2], run[run.rindex("esac"):],
              (root / "lineage.sh").read_text(encoding="utf-8")]
    encoded = json.dumps(shared, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def test_lineage_release_parity():
    """Refresh the pin only after comparing both checkouts in the release workspace."""
    expected = "d533b5f2420935a7b02593e5287ecb9eba2f96fbf7bc0e3934b27a9662d98c8f"
    assert _lineage_release_fingerprint(REPORT_PY.parent) == expected
