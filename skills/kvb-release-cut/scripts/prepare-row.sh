#!/usr/bin/env bash
# Param: DIGEST - sha256 the installed cut.py must have.
# Param: CUT - absolute path of the installed cut.py.
# Param: SHA256SUM - absolute sha256sum that checks it.
# Param: PYTHON - absolute python3 that runs its verify.
# Param: GIT - absolute git that starts the branch.
# Param: REPO - repository whose attested tree is released.
# Param: TREE - the attested tree sha.
# Param: BRANCH - the new branch of the pull request.
# Param: PKGMGR - absolute pkgmgr that writes and stages the version.
# Param: BUMP - major, minor or patch.
# Param: MESSAGE - the release message.
set -euo pipefail
if [ "$#" -ne 11 ]; then
	echo "usage: prepare-row.sh DIGEST CUT SHA256SUM PYTHON GIT REPO TREE BRANCH PKGMGR BUMP MESSAGE" >&2
	exit 2
fi
printf '%s  %s\n' "$1" "$2" | "$3" --check --strict --status
"$4" -I "$2" verify --repo "$6" --tree "$7"
export GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null GIT_CONFIG_KEY_1=core.fsmonitor GIT_CONFIG_VALUE_1=false
git=("$5" -C "$6")
if [ "$("${git[@]}" symbolic-ref --quiet --short HEAD)" != "$8" ]; then
	"${git[@]}" switch --no-track --create "$8"
fi
"$9" release "${10}" --prepare --message="${11}" </dev/null
