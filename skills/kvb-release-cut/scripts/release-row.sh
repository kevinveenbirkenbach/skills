#!/usr/bin/env bash
# Param: DIGEST - sha256 the installed cut.py must have.
# Param: CUT - absolute path of the installed cut.py.
# Param: SHA256SUM - absolute sha256sum that checks it.
# Param: PYTHON - absolute python3 that runs its verify and released.
# Param: REPO - repository whose attested tree is released.
# Param: TREE - the attested tree sha.
# Param: PKGMGR - absolute pkgmgr that cuts the release.
# Param: BUMP - major, minor or patch.
# Param: MESSAGE - the release message.
set -euo pipefail
if [ "$#" -ne 9 ]; then
	echo "usage: release-row.sh DIGEST CUT SHA256SUM PYTHON REPO TREE PKGMGR BUMP MESSAGE" >&2
	exit 2
fi
digest=$1
cut=$2
checker=$3
python=$4
repo=$5
tree=$6
pkgmgr=$7
bump=$8
message=$9
export GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null GIT_CONFIG_KEY_1=core.fsmonitor GIT_CONFIG_VALUE_1=false
printf '%s  %s\n' "$digest" "$cut" | "$checker" --check --strict --status
proof=("$python" -I "$cut" released --repo "$repo" --tree "$tree" --bump "$bump" --message="$message")
before=0
"${proof[@]}" || before=$?
if [ "$before" -ne 3 ]; then
	exit "$before"
fi
"$python" -I "$cut" verify --repo "$repo" --tree "$tree"
# Exception: on a terminal pkgmgr asks "Proceed with the actual release? [y/N]"; a plain Enter releases nothing and still ends with 0.
"$pkgmgr" release "$bump" --no-publish -m "$message" </dev/null ||
	echo "release-row.sh: pkgmgr release ended with $?, which is normal where the branch takes only pull requests" >&2
"${proof[@]}"
