#!/usr/bin/env bash
# Param: $1 - folder requirement 281's managed settings are rendered into through managed-hooks.js, with the
#   must-have skill hooks and the hub hooks `orchestrator.sh hook-render` writes; nothing is installed.
# Param: $2 - a new stage file of Quality; without it the settings installed now keep every key but their hooks.
# Param: $3 - sha256 the stage file must have, as its card shows it; needed with $2.
# Exit codes:
#   1  nothing installed and no stage named, another sha256, or a step failed.
set -euo pipefail

REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
usage="usage: managed-hooks.sh <folder> [<stage file> <its sha256>]"
folder="${1:?${usage}}"
work="$(mktemp -d)"
trap 'rm -rf -- "${work}"' EXIT
stage="${2:-}"
if [[ -n "${stage}" ]]; then
	cp -- "${stage}" "${work}/stage.json"
	if [[ "$(sha256sum <"${work}/stage.json" | cut -d' ' -f1)" != "${3:?${usage}}" ]]; then
		printf '%s\n' "skills: ${stage} does not have the sha256 ${3}; the managed settings stay unrendered" >&2
		exit 1
	fi
else
	stage="$(node -p 'require(process.argv[1]).managedPath()' "${REPO_ROOT}/scripts/hook-set.js")"
	if [[ ! -f "${stage}" ]]; then
		printf '%s\n' "skills: ${stage} is not installed; name Quality's sandbox stage and its sha256 to render the managed settings" >&2
		exit 1
	fi
	node -e 'const { hooks, ...rest } = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8")); console.log(JSON.stringify(rest, null, 2));' "${stage}" >"${work}/stage.json"
fi
bash "${REPO_ROOT}/scripts/orchestrator.sh" hook-render "${work}/hub-hooks.json"
node "${REPO_ROOT}/scripts/managed-hooks.js" "${work}/stage.json" "${work}/hub-hooks.json" "${HOME}/.claude/skills" "${folder}"
