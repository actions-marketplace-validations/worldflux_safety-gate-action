#!/usr/bin/env bash
# Common preflight for install and execution.
set -euo pipefail
if [[ "${WF_MODE:-}" == lineage ]]; then
  if [[ ! "${WF_PIN:-}" =~ ^[0-9a-f]{64}$ ]]; then
    echo "::error::lineage requires a trusted lowercase lineage-sha256"
    exit 2
  fi
  for arg in "${WF_CANDIDATE:-}" "${WF_EVIDENCE:-}" "${WF_BASELINE:--}"; do
    if [[ -z "$arg" || "$arg" =~ ^[[:space:]]+$ || "$arg" == *$'\n'* || "$arg" == *$'\r'* ]]; then
      echo "::error::lineage requires candidate, lineage-evidence and single-line paths"
      exit 2
    fi
  done
  if [[ -n "${WF_FAIL_ON:-}" && "$WF_FAIL_ON" != not-verified ]]; then
    echo "::error::lineage only supports fail-on=not-verified"
    exit 2
  fi
elif [[ -n "${WF_EVIDENCE:-}${WF_PIN:-}" ]]; then
  echo "::error::lineage-evidence and lineage-sha256 require mode=lineage"
  exit 2
fi
