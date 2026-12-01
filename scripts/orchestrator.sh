#!/usr/bin/env bash
# Usage: orchestrator.sh install | migrate | stop | start | check | pin <blob> | runner | hook | idle
#   install  refuse like idle, else migrate, then copy orchestrator/ to
#            ~/.local/share/kvb-orchestrator, write its .env, build and start
#            the container, register the MCP server for Claude Code, build
#            pkgmgr from the newest signed tag of PKGMGR_REPO and enable the
#            tree timer and the cleanup path unit, enable the sessions timer
#            and the offices path unit, enable the resources timer, the
#            GitHub inbox timer, the firewall path unit and timer; re-enable the runner and
#            re-register the hook when the migration took them over; the
#            runner unit is rewritten every time, an enabled runner gets a
#            restart
#   migrate  move every trace of the earlier name to the kvb-orchestrator names
#            once: container, image, code, state, approvals, pinned keys, MCP
#            server, PermissionRequest hook, runner unit; a second run changes
#            nothing
#   stop     refuse like idle, else arm a transient start of an enabled
#            runner REARM_SECONDS later, stop the container, the runner, the
#            offices path unit, the resources and GitHub timers, which write the
#            council roots, keeping them enabled; exit 1 when the container
#            does not stop
#   start    start them again, the units only while enabled
#   check    image imports, container, logs, HTTP, pinned keys, hook, runner,
#            disk; exit 1 when a check fails
#   pin      pin the credential blob the "Passkey registrieren" settings show
#   runner   refuse like idle, else install, enable and restart the runner
#            user service; disable it and exit 1 while the installed
#            council.py, nofollow.py, councilroot.py or rasci.py differ from
#            this tree
#   hook     register the PermissionRequest hook in ~/.claude/settings.json,
#            waiting the hub Settings' hook wait (else HOOK_TIMEOUT), and the
#            same client as async PostToolUse, Stop and UserPromptSubmit hook
#            and as SessionEnd hook, which close the session's cards in the
#            hub, replacing an earlier entry, keeping everything else and the
#            file mode, after a copy to settings.json.before-kvb-orchestrator-hook;
#            refuse while the installed client lacks --bound
#   idle     exit 1 with the hub row's task and job id while runner-job.json
#            in ~/.local/state/kvb-orchestrator names a live pid, the runner
#            running that row, which a stop of the runner would kill; exit 0
#            without the file or for a dead pid
set -euo pipefail

REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
NAME="kvb-orchestrator"
LEGACY="kvb-hub"
HUB="${HOME}/.local/share/${NAME}"
STATE="${HOME}/.local/state/${NAME}"
APPROVALS="${HOME}/.local/state/${NAME}-approvals"
APPROVERS="${HOME}/.config/${NAME}"
UNITS="${HOME}/.config/systemd/user"
COUNCIL_ROOT="${REPO_ROOT}/skills/kvb-org-organize/scripts/councilroot.py"
COUNCIL="$(python3 "${COUNCIL_ROOT}" root)"
KEPT="$(python3 "${COUNCIL_ROOT}" durable)"
SETTINGS="${HOME}/.claude/settings.json"
LOCAL_SETTINGS="${HOME}/.claude/settings.local.json"
HOOK_TIMEOUT=3600
HOOK_WAIT_CAP=3600
CLOSER_TIMEOUT=10
RUNNER="${NAME}-runner.service"
REARM_SECONDS=10
TREE_UNIT="${NAME}-tree"
CLEANUP_UNIT="${NAME}-cleanup"
OFFICES_UNIT="${NAME}-offices"
SESSIONS_UNIT="${NAME}-sessions"
RESOURCES_UNIT="${NAME}-resources"
TOKENS_UNIT="${NAME}-tokens"
GITHUB_UNIT="${NAME}-github"
OPENPROJECT_UNIT="${NAME}-openproject"
MATRIX_UNIT="${NAME}-matrix"
AVATARS_UNIT="${NAME}-avatars"
FIREWALL_UNIT="${NAME}-firewall"
INSTALLED_SKILLS="${HOME}/.claude/skills"
QUEUE_CONFIG="${AGENTS_COUNCIL_CONFIG:-${HOME}/.claude/agents-council/config.json}"
HOST_SCRIPTS=(kvb-org-organize/scripts/council.py kvb-org-organize/scripts/nofollow.py kvb-org-organize/scripts/councilroot.py kvb-org-rasci/scripts/rasci.py kvb-org-operator/scripts/operator.py kvb-org-radio/scripts/radio.py)
TREE_DIR="${HOME}/.local/state/pkgmgr/tree"
PKGMGR_REPO="${PKGMGR_REPO:-https://github.com/kevinveenbirkenbach/package-manager.git}"
IMAGE="${NAME}:local"
FLOOR_GB=15
FAILED=0
TOOK_RUNNER=0
TOOK_HOOK=0

log() { printf '%s\n' "$*"; }
warn() { printf '%s\n' "$*" >&2; }
ok() { printf 'ok    %s\n' "$*"; }
todo() { printf 'todo  %s\n' "$*"; }
fail() {
	printf 'FAIL  %s\n' "$*"
	FAILED=1
}

port_of() {
	sed -n 's/^KVB_ORCHESTRATOR_PORT=//p' "$1"
}

has_systemd() {
	command -v systemctl &>/dev/null && systemctl --user show-environment &>/dev/null
}

# Args: settings file, marker every dropped hook command contains, then
# optionally the command, the PermissionRequest timeout and the timeout of
# the closing hooks (PostToolUse, Stop, UserPromptSubmit, SessionEnd) to
# append; SessionEnd runs in the foreground, since Claude Code may exit
# before an async hook ran.
rewrite_hooks() {
	python3 - "$@" <<'PY'
import json, os, sys
from pathlib import Path

path, (marker, *added) = Path(sys.argv[1]), sys.argv[2:]
settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
events = {"PermissionRequest": ("*", False), "PostToolUse": ("*", True), "Stop": (None, True), "UserPromptSubmit": (None, True), "SessionEnd": (None, False)}
hooks = settings.setdefault("hooks", {})
for event, (matcher, background) in events.items():
    entries = [entry for entry in hooks.get(event, []) if not any(marker in hook.get("command", "") for hook in entry.get("hooks", []))]
    if added:
        timeout = int(added[1] if event == "PermissionRequest" else added[2])
        hook = {"type": "command", "command": added[0], "timeout": timeout, **({"async": True} if background else {})}
        entries.append({**({"matcher": matcher} if matcher else {}), "hooks": [hook]})
    if entries or event in hooks:
        hooks[event] = entries
temporary = path.with_name(f"{path.name}.{os.getpid()}")
temporary.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
temporary.chmod(mode)
temporary.replace(path)
PY
}

# Args: settings files. Prints the matcher of every PermissionRequest entry
# whose hook runs this hub's client, one per line.
hook_matchers() {
	python3 - "${NAME}/client/permission_hook.py" "$@" <<'PY'
import json, sys
from pathlib import Path

marker, *paths = sys.argv[1:]
for path in (Path(name) for name in paths):
    if path.is_file():
        for entry in json.loads(path.read_text(encoding="utf-8")).get("hooks", {}).get("PermissionRequest", []):
            if any(marker in hook.get("command", "") for hook in entry.get("hooks", [])):
                print(entry.get("matcher", ""))
PY
}

move_once() {
	local from="$1" to="$2"
	[[ -e "${from}" ]] || return 0
	if [[ -e "${to}" ]]; then
		warn "skills: kept ${from}: ${to} exists already; merge them by hand"
		return 0
	fi
	mkdir -p "$(dirname -- "${to}")"
	mv "${from}" "${to}"
	log "skills: moved ${from} to ${to}"
}

migrate() {
	local code="${HOME}/.local/share/${LEGACY}" unit="${LEGACY}-runner.service" marker="${LEGACY}/client/permission_hook.py"
	if [[ -f "${code}/compose.yml" ]] && command -v docker &>/dev/null; then
		docker compose --file "${code}/compose.yml" down --remove-orphans || {
			warn "skills: stopping the ${LEGACY} container failed; nothing migrated."
			return 1
		}
	fi
	if command -v docker &>/dev/null && docker image inspect "${LEGACY}:local" &>/dev/null; then
		if docker image rm "${LEGACY}:local" >/dev/null; then log "skills: removed the image ${LEGACY}:local"; else warn "skills: kept the image ${LEGACY}:local: still in use"; fi
	fi
	if [[ -e "${code}" ]]; then
		rm -rf "${code}"
		log "skills: removed ${code}"
	fi
	move_once "${HOME}/.local/state/${LEGACY}" "${STATE}"
	move_once "${HOME}/.local/state/${LEGACY}-approvals" "${APPROVALS}"
	move_once "${HOME}/.config/${LEGACY}" "${APPROVERS}"
	if command -v claude &>/dev/null && claude mcp get "${LEGACY}" &>/dev/null && claude mcp remove --scope user "${LEGACY}" &>/dev/null; then
		log "skills: removed the ${LEGACY} MCP server"
	fi
	if grep -qs "${marker}" "${SETTINGS}"; then
		cp -p "${SETTINGS}" "${SETTINGS}.before-${NAME}-migration"
		rewrite_hooks "${SETTINGS}" "${marker}"
		TOOK_HOOK=1
		log "skills: dropped the ${LEGACY} PermissionRequest hook (copy before: ${SETTINGS}.before-${NAME}-migration)"
	fi
	if grep -qs "${marker}" "${LOCAL_SETTINGS}"; then
		warn "skills: ${LOCAL_SETTINGS} still runs the ${LEGACY} hook; replace it by hand"
	fi
	if [[ -e "${UNITS}/${unit}" ]]; then
		if has_systemd; then
			if [[ "$(systemctl --user is-enabled "${unit}" 2>/dev/null || true)" == "enabled" ]]; then TOOK_RUNNER=1; fi
			systemctl --user disable --now "${unit}" &>/dev/null || true
		fi
		rm -f "${UNITS}/${unit}" "${UNITS}/default.target.wants/${unit}"
		if has_systemd; then systemctl --user daemon-reload; fi
		log "skills: removed the ${unit} user service"
	fi
}

install_hub() {
	command -v docker &>/dev/null || {
		warn "skills: docker not found; skipped the Orchestrator."
		return 0
	}
	local port
	port="$(port_of "${REPO_ROOT}/orchestrator/.env")"
	log "skills: starting the Orchestrator on http://localhost:${port}/"
	rm -rf "${HUB}"
	mkdir -p "${HUB}" "${STATE}" "${APPROVALS}" "${COUNCIL}" "${HOME}/.claude/projects" "${TREE_DIR}" "${UNITS}" "${APPROVERS}" "${KEPT}/resources"
	chmod 700 "${APPROVERS}"
	cp -a "${REPO_ROOT}/orchestrator/." "${HUB}/"
	# client/legacy.py links to the kvb-skill-cleanup script, which the hub must carry as a file; --remove-destination drops the copied link first, so cp never writes through it
	cp -L --remove-destination --preserve=mode,timestamps "${REPO_ROOT}/orchestrator/client/legacy.py" "${HUB}/client/legacy.py"
	# Python loads a cached .pyc whose header matches the source mtime and size, and cp -a keeps the mtime: one planted in the sandbox-writable tree would run on the host
	find -H "${HUB}" \( -name __pycache__ -o -name '*.py[co]' \) -prune -exec rm -rf {} +
	chmod +x "${HUB}/client/permission_hook.py" "${HUB}/client/runner.py" "${HUB}/client/askpass.sh" "${HUB}/client/approval.py" "${HUB}/client/cleanup.py" "${HUB}/client/offices.py" "${HUB}/client/sessions.py" "${HUB}/client/resources.py" "${HUB}/client/github.py" "${HUB}/client/openproject.py" "${HUB}/client/matrix.py" "${HUB}/client/avatars.py" "${HUB}/client/settings_writer.py" "${HUB}/client/skills_index.py"
	log "skills: the PermissionRequest hook client is ${HUB}/client/permission_hook.py"
	log "skills: approvals need a pinned passkey: settings, 'Passkey registrieren', then 'make orchestrator-pin CREDENTIAL=<blob>'; until then every executor refuses"
	mkdir -p "$(dirname -- "${QUEUE_CONFIG}")"
	printf 'KVB_ORCHESTRATOR_USER=%s:%s\nKVB_ORCHESTRATOR_STATE=%s\nKVB_ORCHESTRATOR_COUNCIL=%s\nKVB_ORCHESTRATOR_SKILLS=%s\nKVB_ORCHESTRATOR_PROJECTS=%s\nKVB_ORCHESTRATOR_TREE=%s\nKVB_ORCHESTRATOR_TIMERS=%s\nKVB_ORCHESTRATOR_APPROVERS=%s\nKVB_ORCHESTRATOR_KEPT=%s\nKVB_ORCHESTRATOR_QUEUE_CONFIG=%s\nKVB_ORCHESTRATOR_QUEUE_CONFIG_NAME=%s\n' \
		"$(id -u)" "$(id -g)" "${STATE}" "${COUNCIL}" "${HOME}/.claude/skills" "${HOME}/.claude/projects" "${TREE_DIR}" "${UNITS}" "${APPROVERS}" "${KEPT}" "$(dirname -- "${QUEUE_CONFIG}")" "$(basename -- "${QUEUE_CONFIG}")" >>"${HUB}/.env"
	if ! docker compose --file "${HUB}/compose.yml" build; then
		docker compose --file "${HUB}/compose.yml" stop || true
		warn "skills: building the Orchestrator failed; it stays down until 'bash scripts/orchestrator.sh install' succeeds."
		return 1
	elif ! docker compose --file "${HUB}/compose.yml" up -d; then
		warn "skills: docker compose failed; the Orchestrator stays down until 'make orchestrator-install' succeeds."
	fi
	if ! command -v claude &>/dev/null; then
		warn "skills: claude not found; skipped registering the ${NAME} MCP server."
		return 0
	fi
	claude mcp remove --scope user "${NAME}" &>/dev/null || true
	if claude mcp add --transport http --scope user "${NAME}" "http://127.0.0.1:${port}/mcp"; then
		log "skills: registered the ${NAME} MCP server for Claude Code at user scope"
	else
		warn "skills: registering the ${NAME} MCP server for Claude Code failed."
	fi
}

# Args: scratch directory. Prints the newest v* tag of PKGMGR_REPO that a fully
# trusted key signed and unpacks its tree into <scratch>/src. A fresh clone,
# because the local checkout's config is sandbox-writable and git runs its
# gpg.program, hooks and fsmonitor on the host.
fetch_pkgmgr() {
	local scratch="$1" tag
	if ! git clone --quiet --bare --filter=blob:none "${PKGMGR_REPO}" "${scratch}/mirror"; then
		warn "skills: cloning ${PKGMGR_REPO} failed; the tree timer stays off."
		return 1
	fi
	for tag in $(git -C "${scratch}/mirror" tag --list 'v*' --sort=-v:refname); do
		if git -C "${scratch}/mirror" -c gpg.minTrustLevel=fully verify-tag "${tag}" &>/dev/null; then
			mkdir "${scratch}/src"
			git -C "${scratch}/mirror" archive "${tag}" | tar -x -C "${scratch}/src"
			printf '%s\n' "${tag}"
			return 0
		fi
	done
	warn "skills: no v* tag of ${PKGMGR_REPO} carries a fully trusted signature; the tree timer stays off."
	return 1
}

build_pkgmgr() {
	local scratch tag venv="${HUB}/pkgmgr" built=1
	scratch="$(mktemp -d)"
	if tag="$(fetch_pkgmgr "${scratch}")"; then
		if ! grep -qs '"tree"' "${scratch}/src/src/pkgmgr/cli/parser/branch_cmd.py"; then
			warn "skills: pkgmgr ${tag} has no 'branch tree'; the tree timer stays off until a release has it."
		else
			rm -rf "${venv}"
			if python3 -m venv "${venv}" && "${venv}/bin/pip" install --quiet "${scratch}/src[keyring]"; then
				log "skills: built pkgmgr ${tag} into ${venv}"
				built=0
			else
				warn "skills: installing pkgmgr ${tag} into ${venv} failed; the tree timer stays off."
			fi
		fi
	fi
	rm -rf "${scratch}"
	return "${built}"
}

tree_timer() {
	if ! has_systemd; then
		warn "skills: no systemd user session; the pkgmgr tree file stays unwritten."
		return 0
	fi
	build_pkgmgr || return 0
	cp -f "${HUB}/systemd/${TREE_UNIT}.service" "${HUB}/systemd/${TREE_UNIT}.timer" "${HUB}/systemd/${CLEANUP_UNIT}.service" "${HUB}/systemd/${CLEANUP_UNIT}.path" "${UNITS}/"
	systemctl --user daemon-reload
	systemctl --user enable --now "${TREE_UNIT}.timer" "${CLEANUP_UNIT}.path"
	systemctl --user restart "${TREE_UNIT}.timer"
	log "skills: ${TREE_UNIT}.timer writes ${TREE_DIR}/branch-tree.json a minute after each run while the Orchestrator page polls"
	log "skills: ${CLEANUP_UNIT}.path deletes the merged branches the operator signs in the Artifacts Tree, locally only"
}

sessions_timer() {
	if ! has_systemd; then
		warn "skills: no systemd user session; the agent states stay unknown."
		return 0
	fi
	cp -f "${HUB}/systemd/${SESSIONS_UNIT}.service" "${HUB}/systemd/${SESSIONS_UNIT}.timer" "${UNITS}/"
	systemctl --user daemon-reload
	systemctl --user enable --now "${SESSIONS_UNIT}.timer"
	systemctl --user restart "${SESSIONS_UNIT}.timer"
	log "skills: ${SESSIONS_UNIT}.timer writes ${STATE}/agent-sessions.json every 30 seconds while the Orchestrator page polls and the sessions changed"
}

resources_timer() {
	if ! has_systemd; then
		warn "skills: no systemd user session; the Resources view stays empty."
		return 0
	fi
	cp -f "${HUB}/systemd/${RESOURCES_UNIT}.service" "${HUB}/systemd/${RESOURCES_UNIT}.timer" "${HUB}/systemd/${TOKENS_UNIT}.service" "${HUB}/systemd/${TOKENS_UNIT}.timer" "${UNITS}/"
	systemctl --user daemon-reload
	systemctl --user enable --now "${RESOURCES_UNIT}.timer"
	systemctl --user enable --now "${TOKENS_UNIT}.timer"
	systemctl --user restart "${RESOURCES_UNIT}.timer"
	systemctl --user restart "${TOKENS_UNIT}.timer"
	log "skills: ${RESOURCES_UNIT}.timer samples the host into ${KEPT}/resources every minute, ${TOKENS_UNIT}.timer counts the transcripts' tokens every 10 minutes"
}

github_timer() {
	if ! has_systemd; then
		warn "skills: no systemd user session; the GitHub inbox stays empty."
		return 0
	fi
	cp -f "${HUB}/systemd/${GITHUB_UNIT}.service" "${HUB}/systemd/${GITHUB_UNIT}.timer" "${UNITS}/"
	systemctl --user daemon-reload
	systemctl --user enable --now "${GITHUB_UNIT}.timer"
	systemctl --user restart "${GITHUB_UNIT}.timer"
	log "skills: ${GITHUB_UNIT}.timer samples GitHub through the operator's gh login into ${KEPT}/github every 5 minutes"
}

people_timers() {
	if ! has_systemd; then
		warn "skills: no systemd user session; Matrix messages wait and people show generated faces."
		return 0
	fi
	cp -f "${HUB}/systemd/${MATRIX_UNIT}.service" "${HUB}/systemd/${MATRIX_UNIT}.timer" "${HUB}/systemd/${AVATARS_UNIT}.service" "${HUB}/systemd/${AVATARS_UNIT}.timer" "${UNITS}/"
	systemctl --user daemon-reload
	systemctl --user enable --now "${MATRIX_UNIT}.timer" "${AVATARS_UNIT}.timer"
	systemctl --user restart "${MATRIX_UNIT}.timer" "${AVATARS_UNIT}.timer"
	log "skills: ${MATRIX_UNIT}.timer sends signed Matrix messages and syncs replies every 30 seconds with the keyring token (secret-tool lookup service kvb-orchestrator account matrix); ${AVATARS_UNIT}.timer keeps the people's GitHub pictures in ${KEPT}/people"
}

openproject_timer() {
	if ! has_systemd; then
		warn "skills: no systemd user session; the OpenProject source stays empty."
		return 0
	fi
	cp -f "${HUB}/systemd/${OPENPROJECT_UNIT}.service" "${HUB}/systemd/${OPENPROJECT_UNIT}.timer" "${UNITS}/"
	systemctl --user daemon-reload
	systemctl --user enable --now "${OPENPROJECT_UNIT}.timer"
	systemctl --user restart "${OPENPROJECT_UNIT}.timer"
	log "skills: ${OPENPROJECT_UNIT}.timer reads the ticked OpenProject projects and boards with the keyring's API token into ${KEPT}/openproject every 5 minutes"
}

firewall_unit() {
	if ! has_systemd; then
		warn "skills: no systemd user session; the Firewall shows no settings and signed settings changes wait."
		return 0
	fi
	cp -f "${HUB}/systemd/${FIREWALL_UNIT}.service" "${HUB}/systemd/${FIREWALL_UNIT}.path" "${HUB}/systemd/${FIREWALL_UNIT}.timer" "${UNITS}/"
	systemctl --user daemon-reload
	systemctl --user enable --now "${FIREWALL_UNIT}.path"
	systemctl --user enable --now "${FIREWALL_UNIT}.timer"
	systemctl --user restart "${FIREWALL_UNIT}.timer"
	log "skills: ${FIREWALL_UNIT}.path writes the settings changes the operator signs in the Firewall; ${FIREWALL_UNIT}.timer refreshes the settings view every minute"
}

skills_current() {
	local script
	for script in "${HOST_SCRIPTS[@]}"; do
		cmp -s "${REPO_ROOT}/skills/${script}" "${INSTALLED_SKILLS}/${script}" || return 1
	done
}

offices_unit() {
	if ! has_systemd; then
		warn "skills: no systemd user session; the office changes signed in the Hierarchy view wait."
		return 0
	fi
	if ! skills_current; then
		systemctl --user disable --now "${OFFICES_UNIT}.path" >/dev/null 2>&1 || true
		warn "skills: ${INSTALLED_SKILLS} holds other council.py, nofollow.py, councilroot.py, rasci.py, operator.py or radio.py than this tree; run 'make install' to enable ${OFFICES_UNIT}.path."
		return 0
	fi
	cp -f "${HUB}/systemd/${OFFICES_UNIT}.service" "${HUB}/systemd/${OFFICES_UNIT}.path" "${UNITS}/"
	systemctl --user daemon-reload
	systemctl --user enable --now "${OFFICES_UNIT}.path"
	log "skills: ${OFFICES_UNIT}.path runs council.py for the office changes the operator signs in the Hierarchy view"
}

install_all() {
	idle || return 1
	migrate || return 0
	local hub=0
	install_hub || hub=1
	tree_timer
	sessions_timer
	resources_timer
	github_timer
	openproject_timer
	people_timers
	firewall_unit
	offices_unit
	runner_unit
	if ((TOOK_RUNNER)) || runner_enabled; then runner || true; fi
	if ((TOOK_HOOK)); then
		if [[ -f "${HUB}/client/permission_hook.py" ]]; then hook; else warn "skills: run 'make orchestrator-hook' once the Orchestrator is installed"; fi
	fi
	return "${hub}"
}

stop_all() {
	idle || return 1
	if [[ -f "${HUB}/compose.yml" ]] && command -v docker &>/dev/null; then
		docker compose --file "${HUB}/compose.yml" stop || return 1
	fi
	if has_systemd; then
		arm_runner
		systemctl --user stop "${RUNNER}" "${OFFICES_UNIT}.path" "${OFFICES_UNIT}.service" "${RESOURCES_UNIT}.timer" "${RESOURCES_UNIT}.service" "${TOKENS_UNIT}.timer" "${TOKENS_UNIT}.service" "${GITHUB_UNIT}.timer" "${GITHUB_UNIT}.service" "${OPENPROJECT_UNIT}.timer" "${OPENPROJECT_UNIT}.service" "${MATRIX_UNIT}.timer" "${MATRIX_UNIT}.service" "${AVATARS_UNIT}.timer" "${AVATARS_UNIT}.service" &>/dev/null || true
	fi
}

start_all() {
	if [[ -f "${HUB}/compose.yml" ]] && command -v docker &>/dev/null; then
		docker compose --file "${HUB}/compose.yml" start || warn "skills: starting the Orchestrator failed"
	fi
	if has_systemd; then
		for unit in "${OFFICES_UNIT}.path" "${RESOURCES_UNIT}.timer" "${TOKENS_UNIT}.timer" "${GITHUB_UNIT}.timer" "${OPENPROJECT_UNIT}.timer" "${MATRIX_UNIT}.timer" "${AVATARS_UNIT}.timer" "${RUNNER}"; do
			if [[ "$(systemctl --user is-enabled "${unit}" 2>/dev/null || true)" == "enabled" ]]; then systemctl --user start "${unit}" || true; fi
		done
	fi
}

runner_enabled() {
	has_systemd && [[ "$(systemctl --user is-enabled "${RUNNER}" 2>/dev/null || true)" == "enabled" ]]
}

# A stop issued from inside the runner's own job, a hub row running the
# install, kills the caller before any later start runs; this transient timer
# lives outside the runner and starts it again.
arm_runner() {
	runner_enabled || return 0
	if systemd-run --user --on-active="${REARM_SECONDS}" --collect --quiet systemctl --user start "${RUNNER}"; then
		log "skills: armed a start of ${RUNNER} in ${REARM_SECONDS} s"
	else
		warn "skills: arming the start of ${RUNNER} failed; run make orchestrator-runner if it stays down"
	fi
}

runner_unit() {
	has_systemd || return 0
	[[ -f "${HUB}/systemd/${RUNNER}" ]] || return 0
	cp -f "${HUB}/systemd/${RUNNER}" "${UNITS}/"
	systemctl --user daemon-reload
}

idle() {
	python3 - "${STATE}/runner-job.json" <<'PY'
import json, os, sys
from pathlib import Path


def alive(pid):
    try:
        os.kill(pid, 0)
    except (OSError, OverflowError):
        return False
    return True


try:
    marker = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    pid, job, task = int(marker["pid"]), marker["job"], marker["task"]
except (OSError, ValueError, KeyError, TypeError):
    sys.exit(0)
if pid > 0 and alive(pid):
    sys.exit(f"skills: a hub row runs ({task}, job {job}): the install would stop the runner and kill it; run the install in a terminal once no row runs")
PY
}

runner() {
	idle || return 1
	if ! has_systemd; then
		warn "skills: no systemd user session; the runner is off and approved operator commands wait."
		return 1
	fi
	if ! skills_current; then
		systemctl --user disable --now "${RUNNER}" >/dev/null 2>&1 || true
		warn "skills: ${INSTALLED_SKILLS} holds other council.py, nofollow.py, councilroot.py, rasci.py, operator.py or radio.py than this tree; run 'make install' to enable ${RUNNER}."
		return 1
	fi
	runner_unit
	systemctl --user enable "${RUNNER}"
	systemctl --user restart "${RUNNER}"
	log "skills: the runner service runs the operator commands approved in the Orchestrator ($(systemctl --user is-active "${RUNNER}"))"
}

check_keys() {
	local file="${APPROVERS}/approvers.json"
	if [[ ! -f "${file}" ]]; then
		todo "no pinned passkey: settings, 'Passkey registrieren', then make orchestrator-pin CREDENTIAL=<blob>"
		return 0
	fi
	local modes
	modes="$(stat -c '%a' "${APPROVERS}" "${file}" | paste -sd ' ')"
	if [[ "${modes}" == "700 600" ]]; then
		ok "pinned keys $(python3 -c 'import json,sys; print([c["alg"] for c in json.load(open(sys.argv[1]))["credentials"]])' "${file}") (modes ${modes})"
	else
		fail "pinned key modes are ${modes}, expected 700 600"
	fi
}

check() {
	local port code free
	port="$(port_of "${HUB}/.env")"
	if docker run --rm "${IMAGE}" --help >/dev/null; then ok "image ${IMAGE} imports every module"; else fail "image ${IMAGE} does not start"; fi
	if docker compose --file "${HUB}/compose.yml" ps --status running --services | grep -qx hub; then ok "container running"; else fail "container not running"; fi
	if docker compose --file "${HUB}/compose.yml" logs --tail 200 2>&1 | grep -q Traceback; then
		fail "traceback in the log:"
		docker compose --file "${HUB}/compose.yml" logs --tail 30
	else
		ok "no traceback in the last 200 log lines"
	fi
	code="$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:${port}/" || true)"
	if [[ "${code}" == "200" ]]; then ok "http://localhost:${port}/ answers 200"; else fail "http://localhost:${port}/ answers ${code}"; fi
	check_keys
	matchers="$(hook_matchers "${SETTINGS}" "${LOCAL_SETTINGS}")"
	if [[ -z "${matchers}" ]]; then
		todo "PermissionRequest hook missing: make orchestrator-hook"
	elif grep -qvx '\*' <<<"${matchers}"; then
		todo "PermissionRequest hook matches only ${matchers//$'\n'/, }, not every tool: make orchestrator-hook"
	else
		ok "PermissionRequest hook registered for every tool"
	fi
	if [[ "$(systemctl --user is-active "${RUNNER}" 2>/dev/null || true)" == "active" ]]; then
		ok "runner active; last lines:"
		journalctl --user -u "${RUNNER}" -n 10 --no-pager
	else
		todo "runner off: make orchestrator-runner"
	fi
	if [[ "$(systemctl --user is-active "${TREE_UNIT}.timer" 2>/dev/null || true)" == "active" ]]; then
		ok "${TREE_UNIT}.timer active"
	else
		todo "${TREE_UNIT}.timer off: make orchestrator-install with a signed pkgmgr tag that has 'branch tree'"
	fi
	if [[ "$(systemctl --user is-active "${CLEANUP_UNIT}.path" 2>/dev/null || true)" == "active" ]]; then
		ok "${CLEANUP_UNIT}.path active"
	else
		todo "${CLEANUP_UNIT}.path off: deleting merged branches from the Artifacts Tree waits for make orchestrator-install"
	fi
	if [[ "$(systemctl --user is-active "${SESSIONS_UNIT}.timer" 2>/dev/null || true)" == "active" ]]; then
		ok "${SESSIONS_UNIT}.timer active"
	else
		todo "${SESSIONS_UNIT}.timer off: agent states wait for make orchestrator-install"
	fi
	if [[ "$(systemctl --user is-active "${RESOURCES_UNIT}.timer" 2>/dev/null || true)" == "active" ]]; then
		ok "${RESOURCES_UNIT}.timer active"
	else
		todo "${RESOURCES_UNIT}.timer off: the Resources view waits for make orchestrator-install"
	fi
	if [[ "$(systemctl --user is-active "${FIREWALL_UNIT}.path" 2>/dev/null || true)" == "active" ]]; then
		ok "${FIREWALL_UNIT}.path active"
	else
		todo "${FIREWALL_UNIT}.path off: Firewall settings changes wait for make orchestrator-install"
	fi
	if [[ "$(systemctl --user is-active "${OFFICES_UNIT}.path" 2>/dev/null || true)" == "active" ]]; then
		ok "${OFFICES_UNIT}.path active"
	else
		todo "${OFFICES_UNIT}.path off: office changes from the Hierarchy view wait for make orchestrator-install"
	fi
	free="$(df --output=avail -BG / | tail -1 | tr -dc '0-9')"
	if ((free >= FLOOR_GB)); then ok "/ has ${free} GB free"; else fail "/ has ${free} GB free, floor ${FLOOR_GB} GB"; fi
	return "${FAILED}"
}

pin() {
	[[ -n "${1:-}" ]] || {
		warn "usage: make orchestrator-pin CREDENTIAL=<blob from 'Passkey registrieren'>"
		exit 2
	}
	python3 "${HUB}/client/approval.py" pin --port "$(port_of "${HUB}/.env")" --approvers "${APPROVERS}/approvers.json" --credential "$1"
	check_keys
	return "${FAILED}"
}

# Args: the hub's settings.json and the fallback in seconds. Prints the
# seconds the PermissionRequest hook waits: the whole minutes of its
# hook.wait times 60 when they lie from 1 to 60, at most HOOK_WAIT_CAP,
# else the fallback.
hook_wait() {
	python3 - "$1" "$2" "${HOOK_WAIT_CAP}" <<'PY'
import json, sys
from pathlib import Path

path, fallback, cap = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
try:
    minutes = json.loads(path.read_text(encoding="utf-8"))["hook"]["wait"]
except (OSError, ValueError, KeyError, TypeError):
    minutes = None
print(min(minutes * 60, cap) if type(minutes) is int and 1 <= minutes <= 60 else fallback)
PY
}

hook() {
	local command seconds client="${HUB}/client/permission_hook.py"
	if ! grep -qF -- '"--bound"' "${client}"; then
		warn "skills: ${client} predates the closing hooks; run make install first, then make orchestrator-hook"
		exit 1
	fi
	seconds="$(hook_wait "${STATE}/settings.json" "${HOOK_TIMEOUT}")"
	command="/usr/bin/python3 -E -s \"${client}\" --port $(port_of "${HUB}/.env") --timeout ${seconds} --approvers \"${APPROVERS}/approvers.json\" --replay \"${APPROVALS}/hook.json\" --bound"
	[[ -f "${SETTINGS}" ]] && cp -p "${SETTINGS}" "${SETTINGS}.before-${NAME}-hook"
	rewrite_hooks "${SETTINGS}" "${NAME}/client/permission_hook.py" "${command}" "$((seconds + 10))" "${CLOSER_TIMEOUT}"
	log "skills: registered the PermissionRequest hook (wait ${seconds} s) and its closing hooks in ${SETTINGS} (copy before: ${SETTINGS}.before-${NAME}-hook); restart every Claude Code session to load them"
}

case "${1:-}" in
install) install_all ;;
migrate) migrate ;;
stop) stop_all ;;
start) start_all ;;
check) check ;;
pin) pin "${2:-}" ;;
runner) runner ;;
hook) hook ;;
idle) idle ;;
*)
	warn "usage: orchestrator.sh install | migrate | stop | start | check | pin <blob> | runner | hook | idle"
	exit 2
	;;
esac
