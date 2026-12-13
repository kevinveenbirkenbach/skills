#!/usr/bin/env bash
# Param: $1 - folder requirement 281's managed settings are rendered into through managed-hooks.js, with the
#   must-have skill hooks and the hub hooks `orchestrator.sh hook-render` writes; nothing is installed.
# Param: $2 - stage file, by default the newest managed-settings*.json of Quality's stages in
#   KVB_SANDBOX_STAGES (else ~/.local/state/agents-shared/sandbox-stage1).
# Exit codes:
#   1  no stage file, or a step failed.
set -euo pipefail

REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
folder="${1:?usage: managed-hooks.sh <folder> [<stage file>]}"
stages="${KVB_SANDBOX_STAGES:-${HOME}/.local/state/agents-shared/sandbox-stage1}"
if ! stage="${2:-$(find "${stages}" -maxdepth 1 -type f -name 'managed-settings*.json' -printf '%T@ %p\n' 2>/dev/null | sort -n | tail -n 1 | cut -d' ' -f2-)}" || [[ ! -f "${stage}" ]]; then
	printf '%s\n' "skills: no sandbox stage of Quality in ${stages}; the managed settings stay unrendered" >&2
	exit 1
fi
work="$(mktemp -d)"
trap 'rm -rf -- "${work}"' EXIT
bash "${REPO_ROOT}/scripts/orchestrator.sh" hook-render "${work}/hub-hooks.json"
node "${REPO_ROOT}/scripts/managed-hooks.js" "${stage}" "${work}/hub-hooks.json" "${HOME}/.claude/skills" "${folder}"
