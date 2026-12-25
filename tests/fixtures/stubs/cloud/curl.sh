#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >"$(dirname "$0")/../curl.asked"
while [[ "$1" != -o ]]; do shift; done
cp "${ARCHIVE}" "$2"
