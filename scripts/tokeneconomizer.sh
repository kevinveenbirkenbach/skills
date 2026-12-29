#!/usr/bin/env bash
# Param: $1 plugins-lock.json, holding tokeneconomizer.source, .commit and .patch (relative to the lock).
# Param: $2 the clone directory; cloned anew on each run, for settings inside an older clone can hide a changed file.
set -euo pipefail

lock=$1
clone=$2
PROTECT="AskUserQuestion,Artifact,Skill,Agent,ToolSearch,mcp__kvb-orchestrator__*,mcp__codebase-memory-mcp__*,mcp__plugin_codebase-memory_*"

log() { printf '%s\n' "$*"; }
warn() { printf '%s\n' "$*" >&2; }

if ! command -v git &>/dev/null || ! command -v python3 &>/dev/null; then
	warn "skills: git or python3 not found; skipped TokenEconomizer."
	exit 0
fi
{ read -r source; read -r commit; read -r patch; } < <(python3 -I -c 'import json, os, sys; entry = json.load(open(sys.argv[1]))["tokeneconomizer"]; print(entry["source"], entry["commit"], os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), entry["patch"]), sep="\n")' "${lock}")

mkdir -p "$(dirname -- "${clone}")"
fresh="$(mktemp -d -p "$(dirname -- "${clone}")" .fresh.XXXXXX)"
trap 'rm -rf -- "${fresh}"' EXIT
git clone --quiet --no-checkout "${source}" "${fresh}/clone"
git -C "${fresh}/clone" cat-file -e "${commit}^{commit}" 2>/dev/null || git -C "${fresh}/clone" fetch --quiet origin "${commit}"
git -C "${fresh}/clone" -c advice.detachedHead=false checkout --quiet --detach "${commit}"
git -C "${fresh}/clone" apply "${patch}"
if [[ -e "${clone}" || -L "${clone}" ]]; then
	if diff -r --no-dereference --exclude=.git --exclude=__pycache__ "${clone}" "${fresh}/clone" &>/dev/null; then
		rm -rf -- "${clone}"
	else
		kept="$(mktemp -d -p "$(dirname -- "${clone}")" "$(basename -- "${clone}").before.XXXXXX")"
		mv -T -- "${clone}" "${kept}"
		warn "skills: ${clone} held other files than its pin; they are kept in ${kept}, nothing runs from there."
	fi
fi
mv -T -- "${fresh}/clone" "${clone}"
log "skills: TokenEconomizer at ${commit} with the local security patch ${patch##*/} in ${clone}"

if command -v claude &>/dev/null; then
	claude plugin install tokeneconomizer --marketplace "${clone}" --scope user
else
	log "skills: claude not found; TokenEconomizer skipped for Claude Code."
fi
if command -v codex &>/dev/null; then
	listed="$(codex plugin marketplace list 2>/dev/null || true)"
	if [[ "${listed}" != *"${clone}"* ]]; then
		codex plugin marketplace add "${clone}"
	fi
	codex plugin add tokeneconomizer@tokeneconomizer
	log "skills: TokenEconomizer for Codex takes effect once its hooks are approved: start codex, run /hooks, choose Trust all."
else
	log "skills: codex not found; TokenEconomizer skipped for Codex."
fi
"${clone}/plugin/scripts/te" config set toolprune=propose microskills=envfacts "toolprune_protect=${PROTECT}" --global
log "skills: TokenEconomizer settings: tool pruning only proposes, micro-skills from repeated failures, loop guard on"
