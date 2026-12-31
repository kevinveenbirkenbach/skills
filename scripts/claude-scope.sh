#!/usr/bin/env bash
# Args:
#   [--name NAME] [--resume SESSION] [--] [CLAUDE ARGS...]: start claude in its own systemd user scope
#     agents.slice/claude-<name>-<id>.scope with MemoryHigh and MemoryMax (requirement 328); <id> is the first 8
#     characters of SESSION when resuming, else a fresh random one; NAME defaults to agent. While a queue job of
#     SESSION outlives it, its scope lives on (requirement 475): the resumed one then gets a random end to its name.
#   resume-command NAME SESSION: print the command that resumes SESSION through this launcher.
# Environment:
#   KVB_SYSTEMD_RUN: the systemd-run binary, systemd-run unless set.
#   KVB_CLAUDE: the claude binary, claude unless set.
#   KVB_SCOPE_MEMORY_HIGH, KVB_SCOPE_MEMORY_MAX: the scope's limits, 6G and 8G unless set.
set -euo pipefail

SLICE="agents.slice"
self="${HOME}/.local/bin/claude-scope"

slug() {
	local cleaned
	cleaned="$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9_-' '-')"
	cleaned="${cleaned##-}"
	printf '%s' "${cleaned:0:40}"
}

if [[ "${1:-}" == "resume-command" ]]; then
	if [[ $# -ne 3 ]]; then
		printf 'usage: claude-scope resume-command NAME SESSION\n' >&2
		exit 2
	fi
	printf '%q --name %q --resume %q\n' "${self}" "$2" "$3"
	exit 0
fi

name="agent"
session=""
while [[ $# -gt 0 ]]; do
	case "$1" in
	--name)
		name="${2:?--name takes a name}"
		shift 2
		;;
	--resume)
		session="${2:?--resume takes a session id}"
		shift 2
		;;
	--)
		shift
		break
		;;
	*)
		break
		;;
	esac
done

if [[ -n "${session}" && ! "${session}" =~ ^[A-Za-z0-9-]+$ ]]; then
	printf 'claude-scope: %s is no session id\n' "${session}" >&2
	exit 2
fi
label="$(slug "${name}")"
label="${label:-agent}"
uuid="$(</proc/sys/kernel/random/uuid)"
fresh="${uuid:0:8}"
unit="claude-${label}-"
if [[ -z "${session}" ]]; then
	unit+="${fresh}"
else
	unit+="${session:0:8}"
	if systemctl --user --quiet is-active "${unit}.scope" 2>/dev/null; then
		unit+="-${fresh}"
	fi
fi
resume=()
if [[ -n "${session}" ]]; then
	resume=(--resume "${session}")
fi
exec "${KVB_SYSTEMD_RUN:-systemd-run}" --user --scope --quiet --collect --slice="${SLICE}" --unit="${unit}" \
	-p "MemoryHigh=${KVB_SCOPE_MEMORY_HIGH:-6G}" -p "MemoryMax=${KVB_SCOPE_MEMORY_MAX:-8G}" \
	-- "${KVB_CLAUDE:-claude}" "${resume[@]}" "$@"
