#!/usr/bin/env bash
# Param: $1 - Quality's Docker policy file, root step 6 of requirement 282: installed as the root-owned
#   /etc/kvb-runner/docker-policy.json (mode 0644), the one path client/docker_policy.py POLICY names, and checked
#   with docker_policy.load() of the installed client; a file that fails the check is removed again, so the runner
#   keeps refusing every Docker job. Run only through its sha-pinned operator row, which make runner-check prints.
set -euo pipefail

POLICY="/etc/kvb-runner/docker-policy.json"
CLIENT="/opt/kvb-runner/client"

if ((EUID != 0)); then
	echo "policy.sh: run it as root through its operator row (make runner-check)" >&2
	exit 2
fi
source_file="${1:?policy.sh: name the policy file of Quality}"
[[ -d "${CLIENT}" ]] || {
	echo "policy.sh: ${CLIENT} is missing; run the unit step first" >&2
	exit 1
}
install -d -o root -g root -m 0755 "$(dirname -- "${POLICY}")"
install -o root -g root -m 0644 "${source_file}" "${POLICY}"
if ! /usr/bin/python3 -E -s -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import docker_policy; docker_policy.load(docker_policy.POLICY, 0)' "${CLIENT}"; then
	rm -f "${POLICY}"
	echo "policy.sh: ${source_file} is no valid Docker policy; removed ${POLICY}" >&2
	exit 1
fi
echo "policy.sh: installed ${POLICY}"
