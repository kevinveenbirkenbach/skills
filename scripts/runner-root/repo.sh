#!/usr/bin/env bash
# Param: $1 - the git dir (common dir, e.g. <repo>/.git) kvb-runner may read to fetch a signed commit, the repository
#   step of requirement 282: its files get read and its directories read and traverse access by ACL, new objects
#   inherit it by default ACL, and each parent directory the operator owns gets traverse access only; the worktree
#   and its untracked files (.env) stay unreadable. Run only through its sha-pinned operator row, which make
#   runner-check prints.
set -euo pipefail

RUNNER="kvb-runner"

if ((EUID == 0)); then
	echo "repo.sh: run it as the operator who owns the repository, not as root" >&2
	exit 2
fi
getent passwd "${RUNNER}" >/dev/null || {
	echo "repo.sh: no user ${RUNNER}; run the user step first" >&2
	exit 1
}
gitdir="$(realpath -e -- "${1:?repo.sh: name the git dir of the repository}")"
[[ -f "${gitdir}/HEAD" && -d "${gitdir}/objects" && -d "${gitdir}/refs" ]] || {
	echo "repo.sh: ${gitdir} is no git dir; name its common dir, e.g. <repo>/.git" >&2
	exit 1
}
setfacl -R -m "u:${RUNNER}:rX" "${gitdir}"
find "${gitdir}" -type d -exec setfacl -m "d:u:${RUNNER}:rX" {} +
parent="$(dirname -- "${gitdir}")"
while [[ "${parent}" != "/" ]]; do
	if [[ -O "${parent}" ]]; then
		setfacl -m "u:${RUNNER}:x" "${parent}"
	fi
	parent="$(dirname -- "${parent}")"
done
getfacl --omit-header "${gitdir}" | grep "${RUNNER}"
