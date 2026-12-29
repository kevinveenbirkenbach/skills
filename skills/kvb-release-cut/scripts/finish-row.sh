#!/usr/bin/env bash
# Param: DIGEST - sha256 the installed cut.py must have.
# Param: CUT - absolute path of the installed cut.py.
# Param: SHA256SUM - absolute sha256sum that checks it.
# Param: PYTHON - absolute python3 that runs its verify and released.
# Param: GIT - absolute git that reads the merged tree.
# Param: REPO - repository whose merged release is tagged.
# Param: TREE - the attested tree sha.
# Param: PKGMGR - absolute pkgmgr that tags it.
# Param: BUMP - major, minor or patch.
# Param: MESSAGE - the release message.
set -euo pipefail
if [ "$#" -ne 10 ]; then
	echo "usage: finish-row.sh DIGEST CUT SHA256SUM PYTHON GIT REPO TREE PKGMGR BUMP MESSAGE" >&2
	exit 2
fi
digest=$1
cut=$2
checker=$3
python=$4
git=$5
repo=$6
tree=$7
pkgmgr=$8
bump=$9
message=${10}
export GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null GIT_CONFIG_KEY_1=core.fsmonitor GIT_CONFIG_VALUE_1=false
printf '%s  %s\n' "$digest" "$cut" | "$checker" --check --strict --status
merged=$("$git" -C "$repo" rev-parse --verify 'HEAD^{tree}')
proof=("$python" -I "$cut" released --repo "$repo" --tree "$tree" --merged "$merged" --bump "$bump" --message="$message")
before=0
"${proof[@]}" || before=$?
if [ "$before" -ne 3 ]; then
	exit "$before"
fi
"$python" -I "$cut" verify --repo "$repo" --tree "$tree" --merged "$merged"
"$pkgmgr" release --finish --no-publish --expect-tree "$merged" </dev/null ||
	echo "finish-row.sh: pkgmgr release --finish ended with $?" >&2
"${proof[@]}"
