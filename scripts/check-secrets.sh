#!/usr/bin/env bash
# Fail when a tracked or untracked (not ignored) file holds a secret that is not
# listed in .secrets.baseline.
#
# To accept a finding, run:
#   .venv/bin/detect-secrets scan --baseline .secrets.baseline

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [ ! -x .venv/bin/detect-secrets-hook ]; then
    echo "ERROR: detect-secrets is not installed. Run 'uv sync'." >&2
    exit 1
fi
if [ ! -f .secrets.baseline ]; then
    echo "ERROR: .secrets.baseline is missing." >&2
    exit 1
fi

# The hook rewrites its baseline when line numbers move, so each batch gets a copy.
# Exit status 3 means that only line numbers changed.
scan_batch() {
    local baseline status=0
    baseline=$(mktemp)
    cp .secrets.baseline "$baseline"
    .venv/bin/detect-secrets-hook --baseline "$baseline" "$@" || status=$?
    rm -f "$baseline"
    [ "$status" -eq 0 ] || [ "$status" -eq 3 ]
}
export -f scan_batch

if ! git ls-files -z --cached --others --exclude-standard -- ':!.secrets.baseline' |
    while IFS= read -r -d '' file; do
        # Skip files that are deleted but not committed yet.
        [ ! -f "$file" ] || printf '%s\0' "$file"
    done |
    xargs -0 -n 100 -P 4 bash -c 'scan_batch "$@"' --; then
    echo "ERROR: new secrets found, see above." >&2
    exit 1
fi
echo "PASS: no new secrets"
