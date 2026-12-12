#!/usr/bin/env bash
# Param: $1 - repository owner/name
# Param: $2 - GitHub Actions job id
set -euo pipefail
gh api --allow-escape-sequences "repos/$1/actions/jobs/$2/logs"
