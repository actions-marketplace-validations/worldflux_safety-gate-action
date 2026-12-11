# worldflux/safety-gate-action

GitHub Action wrapper for [`worldflux-cli`](https://pypi.org/project/worldflux-cli/) (`wflux`). Run deterministic P01-P12 safety checks, baseline-vs-PR rollout diffs, and EU Machinery Regulation 2023/1230 substantial modification gates (`mod-gate`) inside your own GitHub runner. Raw `.mcap` bags, LeRobot `.jsonl` rollouts, and policy weights never leave your runner.

## Quick start: PR regression diff

Compare recorded ROS 2 `.mcap` or LeRobot `.jsonl` rollouts from `main` and a pull request branch, write an HTML diff report, and append a Markdown summary directly to the GitHub Actions job page:

```yaml
name: Robot Safety Gate
on: [pull_request]

jobs:
  mcap-diff:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Check safety regressions
        uses: worldflux/safety-gate-action@v1
        with:
          mode: diff
          baseline: ./rollouts/main_baseline.mcap
          candidate: ./rollouts/pr_candidate.mcap
          fail-on: regression
          report-path: ./pr_diff.html
          json-path: ./pr_diff.json
```

If any P01-P12 safety gate regresses or human clearance drops by more than `0.15 m`, `wflux diff` exits with code `2` and blocks the merge.

## EU 2023/1230 & R15.08-3 modification gate

For OTA software or parameter updates in shared-space cobot and AMR deployments, `mode: mod-gate` evaluates kinetic energy deltas (`--mass-kg`), speed-bound drift, and P01-P12 silent failures, then verifies the SHA-256 tamper-evident receipt with `wflux verify-mod-gate`:

```yaml
- name: EU 2023/1230 substantial modification gate
  uses: worldflux/safety-gate-action@v1
  with:
    mode: mod-gate
    baseline: ./rollouts/released.mcap
    candidate: ./rollouts/candidate.mcap
    profile: iso15066
    mass-kg: '85'
    report-path: ./eu_2023_1230_dossier.html
    json-path: ./eu_2023_1230_mod_gate.json
```

## Fleet SARIF upload to code scanning

Scan a directory of `.mcap` or `.jsonl` rollouts in `mode: batch` and upload SARIF 2.1.0 findings to the repository Security tab:

```yaml
jobs:
  fleet-sarif:
    runs-on: ubuntu-latest
    permissions:
      security-events: write
    steps:
      - uses: actions/checkout@v4

      - name: Audit rollout directory
        uses: worldflux/safety-gate-action@v1
        with:
          mode: batch
          inputs-path: ./rollouts
          profile: warehouse-amr
          sarif-path: ./worldflux.sarif
          report-path: ./fleet_heatmap.html

      - uses: github/codeql-action/upload-sarif@v3
        if: always()
        with:
          sarif_file: ./worldflux.sarif
```

## Inputs

| Input | Default | Description |
| :--- | :--- | :--- |
| `mode` | `diff` | Execution mode: `diff`, `mod-gate`, or `batch`. |
| `baseline` | `''` | Baseline rollout path (`.mcap`, `.jsonl`, `.json`) for `diff` or `mod-gate`. |
| `candidate` | `''` | Candidate PR rollout path for `diff` or `mod-gate`. |
| `inputs-path` | `./rollouts` | Directory or space-separated file paths for `batch`. |
| `profile` | `iso15066` | Safety profile: `iso15066`, `warehouse-amr`, or `hospital-sidewalk`. |
| `policy` | `''` | Optional path to a custom `.toml` policy file. |
| `mass-kg` | `85` | Robot mass in kg used for kinetic energy delta checks in `mod-gate`. |
| `fail-on` | `regression` | Exit behavior in `diff` mode (`regression` or `none`). |
| `report-path` | `worldflux_report.html` | Output HTML report path. |
| `json-path` | `worldflux_receipt.json` | Output JSON diff or `mod-gate` receipt path. |
| `sarif-path` | `worldflux.sarif` | Output SARIF 2.1.0 path in `batch` mode. |
| `github-summary` | `true` | Append PR Markdown summary to `GITHUB_STEP_SUMMARY` in `diff` mode. |
| `cli-version` | `2.4.0` | PyPI `worldflux-cli` version (`2.4.0` or `latest`). |

## Outputs

| Output | Description |
| :--- | :--- |
| `report-path` | Path to the generated HTML report or dossier. |
| `json-path` | Path to the generated JSON receipt. |
| `sarif-path` | Path to the generated SARIF 2.1.0 file. |

## Browser audit & sample deliverable

- **Zero-upload browser RAM inspector**: inspect a `.mcap` v0 bag or LeRobot episode locally at [worldflux.ai/audit](https://worldflux.ai/audit).
- **Sample 48h empirical report**: [RoboDojo 788k P01-P12 sample deliverable](https://worldflux.ai/sample-reports/robodojo-788k-sample-deliverable.html).

## License

MIT. See [LICENSE](LICENSE).
