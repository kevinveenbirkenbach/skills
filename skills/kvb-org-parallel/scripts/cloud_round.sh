#!/usr/bin/env bash
set -euo pipefail

usage() {
	printf '%s\n' \
		'usage: KVB_CLAUDE=<claude command> cloud_round.sh LOG_DIR BRANCH SHA256 BRIEF [BRANCH SHA256 BRIEF ...]' \
		'  Starts one claude --cloud session per lane under script, only after every lane passed its guards:' \
		'  BRANCH is cloud/<topic>, belongs to one lane and is named in its BRIEF; BRIEF matches SHA256,' \
		'  holds at most 6144 bytes and passes leaks.py. Prints "lane <branch>: <session URL>" per lane;' \
		'  LOG_DIR/<topic>.log keeps each session log. Exit 2: refused before any start; 1: a lane gave no URL.' >&2
	exit 2
}

refuse() {
	printf 'cloud_round: refused: %s\n' "$1" >&2
	exit 2
}

[[ "${CLAUDE_CODE_REMOTE:-}" != true ]] || refuse "a cloud session starts no other one; its lanes are subagents, see cloud.md"
(($# >= 4 && ($# - 1) % 3 == 0)) || usage
[[ -n "${KVB_CLAUDE:-}" ]] || refuse "KVB_CLAUDE is unset; the row names the claude command, e.g. KVB_CLAUDE=claude"
export KVB_CLAUDE
command -v script >/dev/null || refuse "script (util-linux) is not installed"

leaks="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../kvb-check-leaks/scripts" && pwd)/leaks.py"
session='https://claude\.ai/code/[A-Za-z0-9_/-]+'
limit=6144
logs="$1"
shift
work="$(mktemp -d)"
trap 'rm -rf -- "${work}"' EXIT

branches=()
copies=()
lane=0
while (($#)); do
	branch="$1"
	pin="$2"
	brief="$3"
	shift 3
	lane=$((lane + 1))
	[[ "${branch}" =~ ^cloud/[A-Za-z0-9]+([._-][A-Za-z0-9]+)*$ && "${branch}" != *.lock ]] || refuse "lane ${lane}: branch ${branch} is not cloud/<topic>"
	for seen in "${branches[@]}"; do
		[[ "${seen}" != "${branch}" ]] || refuse "lane ${lane}: branch ${branch} already belongs to another lane"
	done
	log="${logs}/${branch#cloud/}.log"
	if [[ -f "${log}" ]] && grep -qaE "${session}" "${log}"; then
		refuse "lane ${lane}: ${log} already holds a session for ${branch}"
	fi
	[[ "${pin}" =~ ^[0-9a-f]{64}$ ]] || refuse "lane ${lane}: pin ${pin} is no sha256"
	[[ -f "${brief}" ]] || refuse "lane ${lane}: brief ${brief} is no file"
	copy="${work}/lane-${lane}.txt"
	cp -- "${brief}" "${copy}"
	size="$(wc -c <"${copy}")"
	((size <= limit)) || refuse "lane ${lane}: brief ${brief} holds ${size} bytes, over ${limit}"
	sum="$(sha256sum -- "${copy}")"
	[[ "${sum%% *}" == "${pin}" ]] || refuse "lane ${lane}: brief ${brief} has sha256 ${sum%% *}, not its pin ${pin}"
	grep -qF -- "${branch}" "${copy}" || refuse "lane ${lane}: brief ${brief} does not name its branch ${branch}"
	branches+=("${branch}")
	copies+=("${copy}")
done

scan=0
found="$(python3 -I "${leaks}" scan "${copies[@]}")" || scan=$?
((scan == 0)) || refuse "leaks.py exit ${scan} on the briefs (lane-N is lane N): ${found}"

inner="\"\$KVB_CLAUDE\" --cloud \"\$(cat \"\$KVB_BRIEF\")\""
mkdir -p -- "${logs}"
failed=0
for index in "${!branches[@]}"; do
	branch="${branches[index]}"
	log="${logs}/${branch#cloud/}.log"
	code=0
	KVB_BRIEF="${copies[index]}" SHELL=/bin/sh script -q -e -c "${inner}" "${log}" >/dev/null || code=$?
	found=0
	url="$(grep -m1 -aoE "${session}" "${log}")" || found=$?
	((found <= 1)) || refuse "grep failed on ${log} (exit ${found})"
	url="${url%%$'\n'*}"
	if [[ -n "${url}" ]]; then
		printf 'lane %s: %s\n' "${branch}" "${url}"
	else
		printf 'lane %s: no session URL in %s (exit %s)\n' "${branch}" "${log}" "${code}" >&2
		failed=1
	fi
done
exit "${failed}"
