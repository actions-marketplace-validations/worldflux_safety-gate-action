# WorldFlux safety gate GitHub Action

Run [`worldflux-cli` (`wflux`)](https://github.com/worldflux/worldflux-cli) on files already available to a CPU runner. The CLI reads inputs locally. Package installation uses the network, and GitHub receives workflow logs, summaries and any artifacts you choose to publish. Use a self-hosted runner when recordings must stay on your own infrastructure.

## Licensing

This GitHub Action is licensed under the [MIT License](LICENSE).

The WorldFlux CLI (`worldflux-cli`) installed and executed by this Action is separately licensed. The MIT License for this wrapper does not grant additional rights to the CLI.

| Action generation | CLI dependency | CLI license |
| --- | --- | --- |
| v1 compatibility release | `>=2.6.3,<3.0.0` | Apache-2.0 for CLI 2.6.3 |
| v2 | `>=3.0.0,<4.0.0` | Business Source License 1.1 for CLI 3.0.0 |

Historical Action tags and commit pins may use broader CLI dependency ranges. Review the exact `action.yml` and constrain the CLI version when reproducibility or license continuity is required.

WorldFlux CLI v3.0.0 is source-available under the Business Source License 1.1 (`BUSL-1.1`). Non-production use is free. Its Additional Use Grant permits limited internal evaluation and advisory-only CI/CD subject to the license conditions.

Production CI/CD gating and commercial operation of the CLI for third-party audit or hosted services require a separate commercial license unless otherwise permitted by the applicable CLI license.

Setting `fail-on: none` alone does not establish eligibility for free production-connected evaluation. Review how the results and job status are actually used.

CLI versions 2.6.0 through 2.6.3 retain their Apache-2.0 terms. The transition does not revoke rights previously granted for those versions.

Review the [WorldFlux CLI source and license](https://github.com/worldflux/worldflux-cli) and the LICENSE accompanying the exact CLI version you install before enabling production gating.

The v2 examples below require a published Action v2 release and an available compatible CLI 3.x release.

## Check a pull request

Pin `worldflux/safety-gate-action` to a release tag or commit SHA before relying on it in production CI.

```yaml
name: WorldFlux Physical AI Safety Gate
on: [pull_request]

permissions:
  contents: read

jobs:
  worldflux-safety:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
      - name: Run WorldFlux PR Regression Diff
        id: comparison
        uses: worldflux/safety-gate-action@v2
        with:
          mode: diff
          baseline: ./rollouts/main_baseline.mcap
          candidate: ./rollouts/pr_candidate.mcap
          profile: iso15066
          fail-on: regression-or-incomparable
          report-path: ./worldflux-out/pr_diff.html
          json-path: ./worldflux-out/pr_diff.json
          sarif-path: ./worldflux-out/worldflux.sarif
          github-summary: 'true'
      - name: Read the result even if the comparison blocked the job
        if: always()
        env:
          OUTCOME: ${{ steps.comparison.outputs.outcome }}
          VERDICT: ${{ steps.comparison.outputs.verdict }}
        run: printf 'Comparison %s (%s)\n' "$OUTCOME" "$VERDICT"
```

## Supported Modes (`inputs.mode`)

| Mode | Required Inputs | Behavior |
| :--- | :--- | :--- |
| `audit` (default) | `candidate` (or legacy `policy`) | Audits one `.mcap`, `.parquet`, `.jsonl`, `.json`, or inspects `.onnx` weights (checks `nan_inf_weight_count`). |
| `diff` | `baseline`, `candidate` | Compares baseline vs. PR rollout for P01-P12 gate regressions and clearance drops. |
| `batch` | `inputs-path` (default `./rollouts`) | Audits a fleet directory and optionally writes `sarif-path`, `junit-path`, `csv-path`, and `report-path` HTML heatmap. |
| `gate` | `candidate` | Unified release gate combining nominal + 4 counterfactual sweeps, optional `baseline`, `policy-base`, `policy-cand`, and `min-evaluated`. |
| `mod-gate` | `baseline`, `candidate` | EU 2023/1230 Art. 3(16) Substantial Modification Gate (`mass-kg`, `candidate-mass-kg`, `body-region`, `self-evolving-ml`, `unforeseen`, `baseline-onnx`, `candidate-onnx`, `sarif-path`, `junit-path`). |
| `onnx-budget` | `candidate` | Static edge latency heuristic check (`hardware`: `thor-humanoid`/`l4-cloud`/`orin-agx`/`orin-nano`/`x86-cpu`, `hz`: `200`/`100`/`50`/`20`). |
| `curate` | `inputs-path` or `candidate` | Checks episodes for quarantine, calibration and dataset issues. Review the report before excluding data. |
| `chunk-audit` | `candidate` | Locates jumps, stalls and stale actions. Set `hz` to the recorded control rate (default 30) and `chunk-size` to the prediction horizon (default 16). |
| `sim-check` | `candidate` | Checks a simulation configuration. Set `sim-target` and `sim-onnx` to compare the deployment configuration and checkpoint. |

## Advisory checks

Use `fail-on: none` to collect findings without blocking the job. A successful step can still report `passed=false`. Missing files, unusable inputs, invalid configuration and execution failures still block the job. The action evaluates only the current invocation, even when a receipt already exists at `json-path`.

| `outcome` | What to do |
| --- | --- |
| `pass` | The requested check passed. Review its scope before using it for a release. |
| `finding` | Read the summary and inspect the indicated frame, episode or rule. |
| `review` | Inspect curation warnings. The project CLI retains these episodes. Use `fail-on: review` to require human review before merging. |
| `incomplete` | Supply comparable logs or sufficient coverage and repeat the check. |
| `error` | Fix invocation, installation or input problems. No current report is available. |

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

The evaluation step writes `outcome`, `exit_code` (the CLI status), `passed`, `failure_count`, `verdict`, `report_path`, `json_path`, `sarif_path`, `junit_path` and `report_sha256`. Disabling `github-summary` keeps these outputs. Unsupported artifacts and error paths are blank. Earlier setup or installation failures may leave the evaluation step unstarted, so check the job status as well.

The digest follows each CLI command's scope. For ONNX it identifies the file. For batch it identifies the first report. Use the full JSON receipt to review all batch results.

Curation counts quarantined episodes with a minimum of one for dataset-wide failures. Chunk checks count spikes, stalls, stale runs and escalation. ONNX inspection counts nonfinite values, external data problems and malformed tensors. These counts are specific to each mode.
