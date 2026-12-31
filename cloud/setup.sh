#!/usr/bin/env bash
# Args:
#   COMMIT ACCOUNT LOGIN OPERATOR: print the setup text of a claude.ai cloud environment. COMMIT is the full id of a
#     pushed commit, ACCOUNT the label of the Claude account such as account-2, LOGIN the GitHub user its sessions
#     write as, OPERATOR the number of the GitHub user whose messages count.
#   The text loads that one commit, compares one checksum over the names and the content of all its files and hands
#   over to ready.py. Without network or at a difference it installs nothing, says so in one line and in the marker
#   ~/.cloud-ready.json. It always ends with 0: a failing setup keeps every session of the environment from starting.
set -euo pipefail

if [[ $# -ne 4 || ! "$1" =~ ^[0-9a-f]{40}$ || ! "$2" =~ ^account-[1-9][0-9]*$ || ! "$3" =~ ^[A-Za-z0-9-]+$ || ! "$4" =~ ^[0-9]+$ ]]; then
	printf 'usage: setup.sh COMMIT ACCOUNT LOGIN OPERATOR\n  COMMIT is a full commit id; a branch or a tag is refused, for it can move.\n' >&2
	exit 2
fi

content_sum() {
	(cd "$1" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum && find . -type l -printf '%p %l\n' | LC_ALL=C sort) | sha256sum | cut -c-64
}

nothing() {
	grep -Eqs '"state": "(ready|partial)"' ~/.cloud-ready.json || printf '{"norm": 1, "state": "nothing", "commit": "%s", "reason": "%s", "installed": {}}\n' "$1" "$2" >~/.cloud-ready.json
}

stop() {
	printf 'setup: nothing is installed, %s\n' "$2" >&2
	nothing "$1" "$2"
	exit 0
}

setup() {
	local commit="$1" expected="$2"
	shift 2
	work="$(mktemp -d)" || stop "${commit}" 'there is no room for the files'
	trap 'rm -rf "${work}"' EXIT
	curl -fsSL --retry 3 --retry-all-errors --connect-timeout 10 --retry-max-time 25 --max-time 30 -o "${work}/tgz" "https://codeload.github.com/kevinveenbirkenbach/skills/tar.gz/${commit}" || stop "${commit}" 'codeload.github.com did not hand out the files'
	{ mkdir "${work}/skills" && tar -xzf "${work}/tgz" -C "${work}/skills" --strip-components=1; } || stop "${commit}" 'the loaded archive is broken'
	[[ "$(content_sum "${work}/skills")" == "${expected}" ]] || stop "${commit}" 'the loaded files are not those of the commit'
	nothing "${commit}" 'the setup did not start'
	python3 -I "${work}/skills/cloud/ready.py" "${commit}" "$@" </dev/null || echo 'setup: ready.py ended early, ~/.cloud-ready.json says what is there' >&2
}

work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT
printf 'Beside the text the environment needs the variable CLOUD_AGENT_UPLOAD: the https address of the folder for packages.\n' >&2
(cd "$(dirname "${BASH_SOURCE[0]}")/.." && git archive --format=tar "$1") | tar -x -C "${work}"
printf '#!/usr/bin/env bash\n'
declare -f content_sum nothing stop setup
printf 'setup %s %s %s %s %s\nexit 0\n' "$1" "$(content_sum "${work}")" "$2" "$3" "$4"
