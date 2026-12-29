"""Documentation truth, security hygiene, and CLI parity checks for safety-gate-action."""

from __future__ import annotations

import argparse
import re
import shlex
from pathlib import Path

import worldflux_cli
from worldflux_cli.cli import build_parser

REPO_ROOT = Path(__file__).resolve().parents[1]

BANNED_OVERCLAIMS = [
    ("no false green", re.compile(r"\bno\s+false\s+greens?\b", re.IGNORECASE)),
    ("zero false green", re.compile(r"\bzero\s+false\s+greens?\b", re.IGNORECASE)),
    ("synthetic timestamps", re.compile(r"(?<!_)\bsynthetic\s+timestamps?\b", re.IGNORECASE)),
]

RAW_LOG_EMAIL_RE = re.compile(
    r"(?<!don't )(?<!do not )(?<!never )"
    r"(?:email|send|attach)\s+(?:us\s+)?(?:your\s+|a\s+)?raw\s+"
    r"(?:\.mcap|\.bag|\.db3|rosbag)",
    re.IGNORECASE,
)

SHELL_BREAK_TOKENS = {"|", "||", "&&", ";", ">", ">>", "<", "2>&1", "1>&2"}


def test_readme_license_security_and_honesty() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "BUSL-1.1" in readme
    assert "OSI-approved" in readme
    assert "base.sha" in readme, "README.md must show isolated base.sha checkout for PRs"
    assert "http://worldflux.ai" not in readme

    for label, pat in BANNED_OVERCLAIMS:
        hit = pat.search(readme)
        assert hit is None, f"README.md violates '{label}': {hit.group(0)!r}"
    raw_hit = RAW_LOG_EMAIL_RE.search(readme)
    assert raw_hit is None, f"README.md contradicts 0-bytes-uploaded: {raw_hit.group(0)!r}"


def test_ci_example_matches_installed_cli_version() -> None:
    ci_yml = (REPO_ROOT / ".github" / "workflows" / "ci-example.yml").read_text(encoding="utf-8")
    ver = worldflux_cli.__version__
    assert f"worldflux-cli=={ver}" in ci_yml, (
        f"ci-example.yml must pin installed worldflux-cli=={ver}"
    )


def test_readme_wflux_commands_match_live_parser() -> None:
    parser = build_parser()
    sub_action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    subcommands: dict[str, set[str]] = {}
    for name, sp in sub_action.choices.items():
        opts = {"-h", "--help"}
        for act in sp._actions:
            opts.update(act.option_strings)
        subcommands[name] = opts

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    errors: list[str] = []
    for lineno, line in enumerate(readme.splitlines(), start=1):
        for m in re.finditer(r"`([^`\n]+)`", line):
            snippet = m.group(1).strip()
            if not re.match(r"^(?:uvx\s+.*?\s+)?wflux\s+", snippet):
                continue
            try:
                tokens = shlex.split(snippet, comments=True)
            except ValueError:
                tokens = snippet.split()
            for idx, tok in enumerate(tokens):
                if tok != "wflux" or idx + 1 >= len(tokens):
                    continue
                head = tokens[idx + 1]
                if head in ("--version", "-V", "--help", "-h") or head.startswith("<") or head.endswith(":") or head.isupper():
                    continue
                if head not in subcommands:
                    errors.append(f"L{lineno}: unknown subcommand 'wflux {head}' in {snippet!r}")
                    continue
                j = idx + 2
                while j < len(tokens) and tokens[j] not in SHELL_BREAK_TOKENS:
                    arg = tokens[j]
                    if arg.startswith("-") and arg != "-":
                        flag = arg.split("=", 1)[0]
                        if flag not in subcommands[head]:
                            errors.append(f"L{lineno}: unknown flag '{flag}' for 'wflux {head}' in {snippet!r}")
                    j += 1

    assert not errors, "README.md CLI violations:\n  - " + "\n  - ".join(errors)
