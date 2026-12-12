#!/usr/bin/env bash
# Param: $1 - the operator's council directory, root step 8 of requirement 284: the group and other write bits
#   and every ACL entry of kvb-runner on it and its queue.json go, so only the hub writes the queue; a link or a
#   council kvb-runner owns is refused. Run only through its sha-pinned operator row, which make runner-check prints.
set -euo pipefail

RUNNER="kvb-runner"

if ((EUID != 0)); then
	echo "council.sh: run it as root through its operator row (make runner-check)" >&2
	exit 2
fi
council="${1:?council.sh: name the council directory}"
if [[ -L "${council}" || ! -d "${council}" ]]; then
	echo "council.sh: ${council} is no directory" >&2
	exit 1
fi
if [[ "$(stat -c '%U' "${council}")" == "${RUNNER}" ]]; then
	echo "council.sh: ${council} belongs to ${RUNNER}; give it back to the operator first" >&2
	exit 1
fi
chmod go-w "${council}"
if [[ -f "${council}/queue.json" && ! -L "${council}/queue.json" ]]; then
	chmod go-w "${council}/queue.json"
fi
if command -v setfacl >/dev/null; then
	if ! setfacl -x "u:${RUNNER}" "${council}" 2>/dev/null; then
		echo "council.sh: could not remove the ACL entry of ${RUNNER} on ${council}" >&2
	fi
	if ! setfacl -x "d:u:${RUNNER}" "${council}" 2>/dev/null; then
		echo "council.sh: could not remove the default ACL entry of ${RUNNER} on ${council}" >&2
	fi
fi
stat -c '%A %U %n' "${council}"
