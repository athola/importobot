#!/usr/bin/env bash
# Example CI step: convert every export in a folder and fail when one cannot be
# converted.
#
# Usage: pipeline_example.sh [input-folder] [output-folder]

set -uo pipefail

examples=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
input=${1:-$examples/json}
output=${2:-$examples/output/pipeline}
report=$output/conversion_report.txt

mkdir -p "$output"
echo "Importobot conversion report - $(date)" > "$report"

total=0
failed=0
for json_file in "$input"/*.json; do
    [ -f "$json_file" ] || continue
    name=$(basename "$json_file" .json)
    total=$((total + 1))
    if uv run importobot "$json_file" "$output/$name.robot" > /dev/null; then
        echo "SUCCESS: $name" >> "$report"
    else
        echo "FAILED: $name" >> "$report"
        failed=$((failed + 1))
    fi
done

echo "Converted $((total - failed)) of $total files" | tee -a "$report"
[ "$total" -gt 0 ] && [ "$failed" -eq 0 ]
