#!/usr/bin/env bash
# Outputs:
#   "done" or "todo" per one-time root step of the rootless runner (requirements 282 and 284), in order: user,
#   subids, linger, daemon, unit, code, policy, groups, council; for each missing one its NEEDS YOU IN CLI operator row (the
#   step script of scripts/runner-root copied to /root, checked against the sha256 it has now and run); last the row
#   that lets kvb-runner read one repository (repo.sh, run as the operator). Changes nothing.
# Exit codes:
#   1  a step is missing.
set -uo pipefail

REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
STEPS="${REPO_ROOT}/scripts/runner-root"
RUNNER="kvb-runner"
UNIT="kvb-orchestrator-docker-runner.service"
POLICY="/etc/kvb-runner/docker-policy.json"
CODE="/opt/kvb-runner/client"
HUB_CLIENT="${HOME}/.local/share/kvb-orchestrator/client"
OPERATOR_USER="$(id -un)"
MISSING=0

# Param: $1 - the step script under scripts/runner-root; the rest are its arguments.
row() {
	local script="${STEPS}/$1" pinned="/root/kvb-runner-$1" sha
	shift
	sha="$(sha256sum "${script}" | cut -d' ' -f1)"
	printf '      row (NEEDS YOU IN CLI): sudo install -m 0700 %q %q && echo %q | sudo sha256sum -c - && sudo bash %q' "${script}" "${pinned}" "${sha}  ${pinned}" "${pinned}"
	printf ' %q' "$@"
	printf '\n'
}

# Param: $1 - the step name.
# Param: $2 - 0 when the step is done, else missing.
# Param: $3 - what was seen.
# Param: $4... - the row() arguments of a missing step.
report() {
	local name="$1" state="$2" seen="$3"
	shift 3
	if ((state == 0)); then
		printf 'done  %s: %s\n' "${name}" "${seen}"
	else
		printf 'todo  %s: %s\n' "${name}" "${seen}"
		row "$@"
		MISSING=1
	fi
}

in_group() {
	id -nG "$1" 2>/dev/null | tr ' ' '\n' | grep -qx "$2"
}

uid=""
if getent passwd "${RUNNER}" >/dev/null; then
	uid="$(id -u "${RUNNER}")"
	if in_group "${RUNNER}" docker || in_group "${RUNNER}" wheel || in_group "${RUNNER}" sudo; then
		report user 1 "${RUNNER} is in the docker, wheel or sudo group" user.sh
	else
		report user 0 "system user ${RUNNER} (uid ${uid}), in no docker, wheel or sudo group" user.sh
	fi
else
	report user 1 "no user ${RUNNER}" user.sh
fi

if grep -qs "^${RUNNER}:" /etc/subuid && grep -qs "^${RUNNER}:" /etc/subgid; then
	report subids 0 "/etc/subuid and /etc/subgid name ${RUNNER}" subids.sh
else
	report subids 1 "/etc/subuid or /etc/subgid lacks ${RUNNER}" subids.sh
fi

if [[ -e "/var/lib/systemd/linger/${RUNNER}" ]]; then
	report linger 0 "Linger=yes" linger.sh
else
	report linger 1 "no linger for ${RUNNER}" linger.sh
fi

socket="/run/user/${uid:-none}/docker.sock"
if [[ -n "${uid}" && -S "${socket}" ]]; then
	report daemon 0 "rootless socket ${socket}" daemon.sh
else
	report daemon 1 "no rootless socket ${socket}" daemon.sh
fi

unit_user="$(systemctl show "${UNIT}" -p User --value 2>/dev/null)"
unit_env="$(systemctl show "${UNIT}" -p Environment --value 2>/dev/null)"
unit_state="$(systemctl is-active "${UNIT}" 2>/dev/null)"
if [[ "${unit_user}" == "${RUNNER}" && " ${unit_env} " == *" DOCKER_HOST=unix://${socket} "* && "${unit_state}" == "active" ]]; then
	report unit 0 "${UNIT} active as User=${RUNNER} with DOCKER_HOST=unix://${socket}" unit.sh
else
	report unit 1 "${UNIT} is ${unit_state:-unknown} as User=${unit_user:-none}" unit.sh
fi

if [[ -d "${CODE}" ]] && diff -rq --exclude=__pycache__ --exclude='*.pyc' "${HUB_CLIENT}" "${CODE}" >/dev/null 2>&1; then
	report code 0 "${CODE} equals ${HUB_CLIENT}" unit.sh
else
	report code 1 "${CODE} is missing or older than ${HUB_CLIENT}" unit.sh
fi

if [[ -f "${POLICY}" && "$(stat -c '%u' "${POLICY}")" == "0" ]]; then
	report policy 0 "${POLICY} owned by root" policy.sh "<Quality's policy file>"
else
	report policy 1 "no root-owned ${POLICY}; every Docker job is refused until it exists" policy.sh "<Quality's policy file>"
fi

if in_group "${OPERATOR_USER}" docker; then
	report groups 1 "${OPERATOR_USER} is in the docker group and reaches /var/run/docker.sock" groups.sh
else
	report groups 0 "${OPERATOR_USER} is in no docker group" groups.sh
fi

# Param: $1 - a file or directory of the council; prints why kvb-runner may write it, nothing when it may not.
runner_writes() {
	local path="$1" owner mode
	owner="$(stat -c '%U' "${path}")"
	mode="$(stat -c '%a' "${path}")"
	if [[ "${owner}" == "${RUNNER}" ]]; then
		printf '%s belongs to %s' "${path}" "${RUNNER}"
	elif (((8#${mode} & 8#022) != 0)); then
		printf '%s is group or other writable (mode %s)' "${path}" "${mode}"
	elif command -v getfacl >/dev/null && getfacl -cp "${path}" 2>/dev/null | grep -qE "^(default:)?user:${RUNNER}:.w"; then
		printf 'an ACL lets %s write %s' "${RUNNER}" "${path}"
	fi
}

council="$(python3 -I -B "${REPO_ROOT}/skills/kvb-org-organize/scripts/councilroot.py" root)"
if [[ ! -d "${council}" ]]; then
	report council 0 "no council ${council} yet; nobody writes it" council.sh "${council}"
else
	writes="$(runner_writes "${council}")"
	if [[ -z "${writes}" && -e "${council}/queue.json" ]]; then
		writes="$(runner_writes "${council}/queue.json")"
	fi
	if [[ -n "${writes}" ]]; then
		report council 1 "${writes}; ${RUNNER} must reach the queue only through the hub (requirement 284)" council.sh "${council}"
	else
		report council 0 "${RUNNER} has no write access to ${council}; the hub holds its queue slots" council.sh "${council}"
	fi
fi

repo_sha="$(sha256sum "${STEPS}/repo.sh" | cut -d' ' -f1)"
printf 'info  repos: each repository a Docker job names needs read access for %s, once, as %s:\n' "${RUNNER}" "${OPERATOR_USER}"
printf "      row (NEEDS YOU IN CLI): f=\$(mktemp) && cp %q \"\$f\" && echo \"%s  \$f\" | sha256sum -c - && bash \"\$f\" <git dir>; rm -f \"\$f\"\n" "${STEPS}/repo.sh" "${repo_sha}"

exit "${MISSING}"
