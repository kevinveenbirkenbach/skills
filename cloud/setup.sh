#!/usr/bin/env bash
# Args:
#   COMMIT ACCOUNT LOGIN OPERATOR: print the setup text of a claude.ai cloud environment. COMMIT is the full id of a
#     pushed commit, ACCOUNT the label of the Claude account such as account-2, LOGIN the GitHub user its sessions
#     write as, OPERATOR the number of the GitHub user whose messages count.
#   The text loads that one commit, compares one checksum over the names and the content of all its files and stops
#   at a difference before anything is installed.
set -euo pipefail

if [[ $# -ne 4 || ! "$1" =~ ^[0-9a-f]{40}$ || ! "$2" =~ ^account-[1-9][0-9]*$ || ! "$3" =~ ^[A-Za-z0-9-]+$ || ! "$4" =~ ^[0-9]+$ ]]; then
	printf 'usage: setup.sh COMMIT ACCOUNT LOGIN OPERATOR\n  COMMIT is a full commit id; a branch or a tag is refused, for it can move.\n' >&2
	exit 2
fi

content_sum() {
	(cd "$1" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum && find . -type l -printf '%p %l\n' | LC_ALL=C sort) | sha256sum | cut -c-64
}

work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT
printf 'Beside the text the environment needs the variable CLOUD_AGENT_UPLOAD: the https address of the folder for packages.\n' >&2
(cd "$(dirname "${BASH_SOURCE[0]}")/.." && git archive --format=tar "$1") | tar -x -C "${work}"
expected="$(content_sum "${work}")"
cat <<TEXT
#!/usr/bin/env bash
set -euo pipefail
$(declare -f content_sum)
work="\$(mktemp -d)"
curl -fsSL --retry 3 --retry-all-errors -o "\${work}/skills.tgz" https://codeload.github.com/kevinveenbirkenbach/skills/tar.gz/$1
mkdir "\${work}/skills"
tar -xzf "\${work}/skills.tgz" -C "\${work}/skills" --strip-components=1
if [[ "\$(content_sum "\${work}/skills")" != ${expected} ]]; then
	echo "setup: the loaded files are not those of commit $1, nothing is installed" >&2
	exit 1
fi
python3 -I "\${work}/skills/cloud/ready.py" $1 $2 $3 $4
TEXT
