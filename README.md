# WorldFlux safety gate GitHub Action (`worldflux/safety-gate-action@v1`)

Zero-upload WF-12 (`P01-P12`) and EU Machinery Regulation `2023/1230` Art. 3(16) CI safety gate powered by [`worldflux-cli` (`wflux`)](https://pypi.org/project/worldflux-cli/). Runs offline on standard CPU runners with zero raw telemetry uploaded.

## Quick start (PR regression diff)

```yaml
name: WorldFlux Physical AI Safety Gate
on: [pull_request]

permissions:
  contents: read

jobs:
  worldflux-safety:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run WorldFlux PR Regression Diff
        uses: worldflux/safety-gate-action@v1
        with:
          mode: diff
          baseline: ./rollouts/main_baseline.mcap
          candidate: ./rollouts/pr_candidate.mcap
          profile: iso15066
          fail-on: regression
          report-path: ./worldflux-out/pr_diff.html
          json-path: ./worldflux-out/pr_diff.json
          sarif-path: ./worldflux-out/worldflux.sarif
          github-summary: 'true'
```

## Supported Modes (`inputs.mode`)

| Mode | Required Inputs | Behavior |
| :--- | :--- | :--- |
| `audit` (default) | `candidate` (or legacy `policy`) | Audits one `.mcap`, `.parquet`, `.jsonl`, `.json`, or inspects `.onnx` weights (checks `nan_inf_weight_count`). |
| `diff` | `baseline`, `candidate` | Compares baseline vs. PR rollout for P01-P12 gate regressions and clearance drops. |
| `batch` | `inputs-path` (default `.`) | Audits a fleet directory (`./rollouts`) and optionally writes `sarif-path`, `junit-path`, `csv-path`, and `report-path` HTML heatmap. |
| `gate` | `candidate` | Unified release gate combining nominal + 4 counterfactual sweeps, optional `baseline`, `policy-base`, `policy-cand`, and `min-evaluated`. |
| `mod-gate` | `baseline`, `candidate` | EU 2023/1230 Art. 3(16) Substantial Modification Gate (`mass-kg`, `candidate-mass-kg`, `body-region`, `self-evolving-ml`, `unforeseen`, `baseline-onnx`, `candidate-onnx`, `sarif-path`, `junit-path`). |
| `onnx-budget` | `candidate` | Static edge latency heuristic check (`hardware`: `thor-humanoid`/`l4-cloud`/`orin-agx`/`orin-nano`/`x86-cpu`, `hz`: `200`/`100`/`50`/`20`). |

## Optional inputs and codec support

- `policy-file`: Custom `worldflux.toml` path overriding `profile`.
- `perturb` / `scenarios`: Comma-separated counterfactual sweeps (e.g. `blind-corner,wet-floor`) forwarded to `audit`, `diff`, and `gate` modes.
- `junit-path` / `csv-path` / `export-fixes`: Opt-in output artifact paths for JUnit XML, fleet RFC-4180 CSV, and hard-negative `.jsonl` frames.
- `python-version`: Python version pin for `actions/setup-python` (defaults to `3.12`).
- `ignore-non-kinematic: 'true'` passes `--ignore-non-kinematic` to skip auxiliary ROS 2 topics (`/tf`, `/rosout`, `/clock`, `/diagnostics`, `CameraInfo`, `Image`).
- `install-zstd: 'true'` (default) installs `zstandard` automatically on Python `< 3.14` for ROS 2 Zstd `.mcap` chunks (Python `>= 3.14` uses stdlib `compression.zstd`).
- `install-lz4: 'true'` installs `lz4` for ROS 2 LZ4 `.mcap` chunks.
- `install-parquet: 'true'` installs `pyarrow` for LeRobot `.parquet` trajectories.

## Outputs

`passed`, `failure_count`, `verdict`, `report_path`, `json_path`, `sarif_path`, `junit_path`, `report_sha256` are written to `$GITHUB_OUTPUT` whenever available (including on failing exits), even when `github-summary: 'false'`.

