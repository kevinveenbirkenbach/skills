#!/usr/bin/env bash
# Args:
#   install | migrate | stop | start | check | pin <blob> | runner | hook | hook-render <file> | idle | drain set|wait|clear [status]
#   install  join the drain of an install above, else drain the runner like drain set and wait (refuse
#            like idle while the installed runner predates the drain), else migrate, then copy
#            orchestrator/ to ~/.local/share/kvb-orchestrator, write its .env, build and start
#            the container, register the MCP server for Claude Code, build
#            pkgmgr from the newest signed tag of PKGMGR_REPO and enable the
#            tree timer and the cleanup path unit, enable the sessions timer
#            and the offices path unit, enable the resources timer, the
#            GitHub inbox timer, the firewall path unit and timer; re-enable the runner and
#            re-register the hook when the migration took them over; the runner unit is
#            rewritten every time, an enabled runner gets a restart; the drain ends on every exit
#   migrate  move every trace of the earlier name to the kvb-orchestrator names
#            once: container, image, code, state, approvals, pinned keys, MCP
#            server, PermissionRequest hook, runner unit; a second run changes
#            nothing
#   stop     refuse like idle, else arm a transient start of an enabled
#            runner REARM_SECONDS later, stop the container, the runner, the
#            offices path unit, the resources and GitHub timers, which write the
#            council roots, keeping them enabled; exit 1 when the container
#            does not stop; inside the drain of an install above wait like drain wait and keep the runner
#   start   start them again, the units only while enabled
#   check    image imports, container, logs, HTTP, pinned keys, hook, runner,
#            disk; exit 1 when a check fails
#   pin      pin the credential blob the "Register passkey" settings show
#   runner   refuse like idle (inside the drain of an install above: wait like drain wait), else install, enable and restart the runner
#            user service; inside a drained install an active runner that holds rows
#            restarts itself once they ended instead (drain.py swap); disable it and exit 1
#            while the installed council.py, nofollow.py, councilroot.py or rasci.py differ from
#            this tree; then report whether the rootless Docker runner
#            (requirement 282), a system unit the root rows of make runner-check install, runs as kvb-runner
#   hook    register the PermissionRequest hook in ~/.claude/settings.json,
#            waiting the hub Settings' hook wait (else HOOK_TIMEOUT), and the
#            same client as async PostToolUse, PostToolUseFailure, Stop, UserPromptSubmit and SubagentStop hook
#            and as SessionEnd hook, which close the session's cards in the
#            hub, replacing an earlier entry, keeping everything else and the
#            file mode, after a copy to settings.json.before-kvb-orchestrator-hook;
#            refuse while the installed client lacks --bound; once the
#            managed settings hold the client (requirement 281), drop these
#            hooks from ~/.claude/settings.json instead
#   hook-render <file>
#            write the hooks `hook` registers into <file>, for
#            scripts/managed-hooks.sh
#   idle    exit 1 naming each hub row (task, job id) whose marker in ~/.local/state/kvb-orchestrator/runner-jobs
#            (or an older runner's runner-job.json there) names a live pid, the runner a stop would kill with that row
#   drain   the runner drain of make install (drain.py, requirement 304), held by KVB_INSTALL_DRAIN_PID, which install,
#            stop and runner join; set exits 3 while the installed runner predates the drain; clear warns for a status not 0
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
DOCKER_RUNNER="${NAME}-docker-runner.service"
DOCKER_RUNNER_USER="kvb-runner"
DOCKER_JOB="kvb-docker-job"
REARM_SECONDS=10
TREE_UNIT="${NAME}-tree"
CLEANUP_UNIT="${NAME}-cleanup"
OFFICES_UNIT="${NAME}-offices"
SESSIONS_UNIT="${NAME}-sessions"
RESOURCES_UNIT="${NAME}-resources"
TOKENS_UNIT="${NAME}-tokens" USE_UNIT="${NAME}-use"
GITHUB_UNIT="${NAME}-github" PACKAGES_UNIT="${NAME}-packages"
OPENPROJECT_UNIT="${NAME}-openproject"
MATRIX_UNIT="${NAME}-matrix" CHANNELS_UNIT="${NAME}-channels" MAIL_UNIT="${NAME}-mail"
AVATARS_UNIT="${NAME}-avatars" BELTS_UNIT="${NAME}-belts"
CONNECTIONS_UNIT="${NAME}-connections"
FLOWS_UNIT="${NAME}-flows"
FIREWALL_UNIT="${NAME}-firewall"
MASTER_UNIT="${NAME}-master"
MASTER_APPLY_UNIT="${NAME}-master-apply"
INSTALLED_SKILLS="${HOME}/.claude/skills"
QUEUE_CONFIG="${AGENTS_COUNCIL_CONFIG:-${HOME}/.claude/agents-council/config.json}"
HOST_SCRIPTS=(kvb-org-organize/scripts/council.py kvb-org-organize/scripts/nofollow.py kvb-org-organize/scripts/councilroot.py kvb-org-rasci/scripts/rasci.py kvb-org-rasci/scripts/core/setoptions.py kvb-org-operator/scripts/operator.py kvb-org-radio/scripts/radio.py)
FLOW_SCRIPTS=(kvb-git-flow/scripts/flow.py kvb-git-flow/scripts/merging.py kvb-git-flow/scripts/reference-transaction.sh)
TREE_DIR="${HOME}/.local/state/pkgmgr/tree"
PKGMGR_REPO="${PKGMGR_REPO:-https://github.com/kevinveenbirkenbach/package-manager.git}"
IMAGE="${NAME}:local"
FLOOR_GB=15 CPUS=8
FAILED=0
TOOK_RUNNER=0
TOOK_HOOK=0 DRAINED=0

drain() { python3 -B "${REPO_ROOT}/orchestrator/client/drain.py" "$1" "${APPROVALS}" "${STATE}" "${KVB_INSTALL_DRAIN_PID:-$$}"; }
undrain() { drain clear || true; (($1 == 0)) || warn "skills: the install failed (exit $1); the drain ended, the runner claims rows again"; }
log(){ printf '%s\n' "$*"; }
warn() { printf '%s\n' "$*" >&2; }
ok() { printf 'ok    %s\n' "$*"; }
todo() { printf 'todo  %s\n' "$*"; }
fail() {
	printf 'FAIL  %s\n' "$*"
	FAILED=1
}

port_of() { sed -n 's/^KVB_ORCHESTRATOR_PORT=//p' "$1"; }
principal_port_of() { sed -n 's/^KVB_ORCHESTRATOR_PRINCIPAL_PORT=//p' "$1"; }

has_systemd() {
	command -v systemctl &>/dev/null && systemctl --user show-environment &>/dev/null
}

# Args:
#   settings file, marker every dropped hook command contains, then
#   optionally the command, the PermissionRequest timeout and the timeout of
#   the closing hooks (PostToolUse, PostToolUseFailure, Stop, UserPromptSubmit, SubagentStop, SessionEnd) to
#   append.
# Exception: SessionEnd runs in the foreground, since Claude Code may exit
# before an async hook ran.
rewrite_hooks() {
	python3 - "$@" <<'PY'
import json, os, sys
from pathlib import Path

path, (marker, *added) = Path(sys.argv[1]), sys.argv[2:]
settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
events = {"PermissionRequest": ("*", False), "PostToolUse": ("*", True), "PostToolUseFailure": ("*", True), "Stop": (None, True), "UserPromptSubmit": (None, True), "SubagentStop": (None, True), "SessionEnd": (None, False)}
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
			systemctl --user disable --now "${unit}" &>/dev/null || warn "skills: the ${unit} user service does not stop; run 'systemctl --user stop ${unit}', or two runners work on one hub"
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
	log "skills: starting the Orchestrator on http://localhost:${port}/, the principal door on http://localhost:$(principal_port_of "${REPO_ROOT}/orchestrator/.env")/principal/ (the only port to forward to a remote agent)"
	if ! python3 -I "${REPO_ROOT}/orchestrator/vendor/fetch.py"; then
		warn "skills: fetching the pinned vendor files failed; the Orchestrator stays as it is until 'make orchestrator-install' can reach registry.npmjs.org."
		return 1
	fi
	rm -rf "${HUB}"
	mkdir -p "${HUB}" "${STATE}" "${APPROVALS}" "${COUNCIL}" "${HOME}/.claude/projects" "${TREE_DIR}" "${UNITS}" "${APPROVERS}" "${KEPT}/resources"
	chmod 700 "${APPROVERS}"
	cp -a "${REPO_ROOT}/orchestrator/." "${HUB}/"
	# client/legacy.py links to the kvb-skill-cleanup script, which the hub must carry as a file; --remove-destination drops the copied link first, so cp never writes through it
	cp -L --remove-destination --preserve=mode,timestamps "${REPO_ROOT}/orchestrator/client/legacy.py" "${HUB}/client/legacy.py"
	# Python loads a cached .pyc whose header matches the source mtime and size, and cp -a keeps the mtime: one planted in the sandbox-writable tree would run on the host
	find -H "${HUB}" \( -name __pycache__ -o -name '*.py[co]' \) -prune -exec rm -rf {} +
	chmod +x "${HUB}/client/permission_hook.py" "${HUB}/client/runner.py" "${HUB}/client/runner-row" "${HUB}/client/runner-admit" "${HUB}/client/askpass.sh" "${HUB}/client/approval.py" "${HUB}/client/cleanup.py" "${HUB}/client/offices.py" "${HUB}/client/sessions.py" "${HUB}/client/resources.py" "${HUB}/client/account_use.py" "${HUB}/client/github.py" "${HUB}/client/openproject.py" "${HUB}/client/matrix.py" "${HUB}/client/channels.py" "${HUB}/client/mail.py" "${HUB}/client/avatars.py" "${HUB}/client/belts.py" "${HUB}/client/connections.py" "${HUB}/client/settings_writer.py" "${HUB}/client/skills_index.py" "${HUB}/client/connect.py"
	bash "${REPO_ROOT}/scripts/client-venv.sh" "${HUB}" || warn "skills: building ${HUB}/client-venv failed; the connections service cannot start until an install builds it."
	python3 -c 'import json, sys; open(sys.argv[1], "w", encoding="utf-8").write(json.dumps({"repo": sys.argv[2]}) + "\n")' "${STATE}/source.json" "${REPO_ROOT}"
	log "skills: the PermissionRequest hook client is ${HUB}/client/permission_hook.py"
	log "skills: approvals need a pinned passkey: settings, 'Register passkey', then 'make orchestrator-pin CREDENTIAL=<blob>'; until then every executor refuses"
	mkdir -p "$(dirname -- "${QUEUE_CONFIG}")"
	printf 'KVB_ORCHESTRATOR_USER=%s:%s\nKVB_ORCHESTRATOR_STATE=%s\nKVB_ORCHESTRATOR_COUNCIL=%s\nKVB_ORCHESTRATOR_SKILLS=%s\nKVB_ORCHESTRATOR_PROJECTS=%s\nKVB_ORCHESTRATOR_TREE=%s\nKVB_ORCHESTRATOR_TIMERS=%s\nKVB_ORCHESTRATOR_APPROVERS=%s\nKVB_ORCHESTRATOR_KEPT=%s\nKVB_ORCHESTRATOR_QUEUE_CONFIG=%s\nKVB_ORCHESTRATOR_QUEUE_CONFIG_NAME=%s\nKVB_ORCHESTRATOR_OPERATOR_SCRIPTS=%s\nKVB_ORCHESTRATOR_CPUS=%s\n' \
		"$(id -u)" "$(id -g)" "${STATE}" "${COUNCIL}" "${HOME}/.claude/skills" "${HOME}/.claude/projects" "${TREE_DIR}" "${UNITS}" "${APPROVERS}" "${KEPT}" "$(dirname -- "${QUEUE_CONFIG}")" "$(basename -- "${QUEUE_CONFIG}")" "${REPO_ROOT}/operator-scripts" "$(($(nproc) < CPUS ? $(nproc) : CPUS))" >>"${HUB}/.env"
	if ! docker compose --file "${HUB}/compose.yml" build; then
		docker compose --file "${HUB}/compose.yml" stop || warn "skills: the Orchestrator of before does not stop and runs on; run 'docker compose --file ${HUB}/compose.yml stop'"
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
	if claude mcp add --scope user "${NAME}" -- "${HUB}/client-venv/bin/python" "${HUB}/client/mcp_proxy.py" "http://127.0.0.1:${port}/mcp"; then
		log "skills: registered the ${NAME} MCP server for Claude Code at user scope as the stdio signing proxy; each session binds its key once the operator signs it in the hub"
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
		elif [[ "$("${venv}/bin/python" -m pip show kpmx 2>/dev/null || true)" =~ (^|$'\n')Version:\ ([^$'\n']+) && "${BASH_REMATCH[2]}" == "${tag#v}" ]]; then
			log "skills: pkgmgr ${tag} is already built into ${venv}; skipped the reinstall"
			built=0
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
	cp -f "${HUB}/systemd/${RESOURCES_UNIT}.service" "${HUB}/systemd/${RESOURCES_UNIT}.timer" "${HUB}/systemd/${TOKENS_UNIT}.service" "${HUB}/systemd/${TOKENS_UNIT}.timer" "${HUB}/systemd/${USE_UNIT}.service" "${HUB}/systemd/${USE_UNIT}.timer" "${UNITS}/"
	systemctl --user daemon-reload
	local unit; for unit in "${RESOURCES_UNIT}" "${TOKENS_UNIT}" "${USE_UNIT}"; do
		systemctl --user enable --now "${unit}.timer"
		systemctl --user restart "${unit}.timer"
	done
	log "skills: ${RESOURCES_UNIT}.timer samples the host into ${KEPT}/resources every minute, ${TOKENS_UNIT}.timer counts the transcripts' tokens every 10 minutes, ${USE_UNIT}.timer reads what Claude Code says about the use of the signed-in account every 15 minutes"
}

github_timer() {
	if ! has_systemd; then
		warn "skills: no systemd user session; the GitHub inbox stays empty."
		return 0
	fi
	local kind; for kind in service timer; do cp -f "${HUB}/systemd/${GITHUB_UNIT}.${kind}" "${UNITS}/"; cp -f "${HUB}/client/units/packages.${kind}" "${UNITS}/${PACKAGES_UNIT}.${kind}"; done
	systemctl --user daemon-reload
	systemctl --user enable --now "${GITHUB_UNIT}.timer" "${PACKAGES_UNIT}.timer"
	systemctl --user restart "${GITHUB_UNIT}.timer" "${PACKAGES_UNIT}.timer"
	log "skills: ${GITHUB_UNIT}.timer samples GitHub through the operator's gh login into ${KEPT}/github every 5 minutes; ${PACKAGES_UNIT}.timer fetches the packages of the cloud agents every 2 minutes"
}

people_timers() {
	if ! has_systemd; then
		warn "skills: no systemd user session; Matrix messages wait and people show generated faces."
		return 0
	fi
	cp -f "${HUB}/systemd/${MATRIX_UNIT}.service" "${HUB}/systemd/${MATRIX_UNIT}.timer" "${HUB}/systemd/${CHANNELS_UNIT}.service" "${HUB}/systemd/${CHANNELS_UNIT}.timer" "${HUB}/systemd/${MAIL_UNIT}.service" "${HUB}/systemd/${MAIL_UNIT}.timer" "${HUB}/systemd/${AVATARS_UNIT}.service" "${HUB}/systemd/${AVATARS_UNIT}.timer" "${HUB}/systemd/${BELTS_UNIT}.service" "${HUB}/systemd/${BELTS_UNIT}.timer" "${HUB}/systemd/${CONNECTIONS_UNIT}.service" "${HUB}/systemd/${CONNECTIONS_UNIT}.timer" "${UNITS}/"
	systemctl --user daemon-reload
	systemctl --user enable --now "${MATRIX_UNIT}.timer" "${CHANNELS_UNIT}.timer" "${MAIL_UNIT}.timer" "${AVATARS_UNIT}.timer" "${BELTS_UNIT}.timer" "${CONNECTIONS_UNIT}.timer"
	systemctl --user restart "${MATRIX_UNIT}.timer" "${CHANNELS_UNIT}.timer" "${MAIL_UNIT}.timer" "${AVATARS_UNIT}.timer" "${BELTS_UNIT}.timer" "${CONNECTIONS_UNIT}.timer"
	log "skills: ${MATRIX_UNIT}.timer sends signed Matrix messages and syncs replies every 30 seconds with the keyring token (secret-tool lookup service kvb-orchestrator account matrix); ${CHANNELS_UNIT}.timer relays the external identities ~/.config/kvb-orchestrator/channels.json maps between their Matrix rooms and the radio every 30 seconds with the same token; ${MAIL_UNIT}.timer sends the signed mails of channels and reads the answers to them every 2 minutes once ~/.config/kvb-orchestrator/mail.json names the mail servers, with the keyring password (secret-tool lookup service kvb-orchestrator account mail); ${AVATARS_UNIT}.timer keeps the pictures of the operator and the people in ${KEPT}/people; ${BELTS_UNIT}.timer recomputes the belts once a day from public GitHub figures and the agents' own records into ${STATE}/belts.json; ${CONNECTIONS_UNIT}.timer stores the account popup's credentials in the Secret Service and reports the connections every 60 seconds"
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

master_units() {
	if ! has_systemd; then
		warn "skills: no systemd user session; the master cleanup sheet stays empty."
		return 0
	fi
	local unit
	for unit in "${MASTER_UNIT}.service" "${MASTER_UNIT}.timer" "${MASTER_UNIT}.path" "${MASTER_APPLY_UNIT}.service" "${MASTER_APPLY_UNIT}.path"; do
		sed "s|@SKILLS_REPO@|${REPO_ROOT}|g" "${HUB}/systemd/${unit}" >"${UNITS}/${unit}"
	done
	systemctl --user daemon-reload
	systemctl --user enable --now "${MASTER_UNIT}.timer" "${MASTER_UNIT}.path" "${MASTER_APPLY_UNIT}.path"
	systemctl --user restart "${MASTER_UNIT}.timer"
	log "skills: ${MASTER_UNIT}.timer plans the master cleanup every 10 minutes while the Orchestrator page polls; ${MASTER_UNIT}.path plans at once when the sheet opens; ${MASTER_APPLY_UNIT}.path applies the items the operator signs"
}

flows_units() {
	if ! has_systemd; then
		warn "skills: no systemd user session; the branch flows of kvb-git-flow merge only when flow.py apply runs by hand."
		return 0
	fi
	skills_current "${FLOWS_UNIT}.timer ${FLOWS_UNIT}.path" "${FLOW_SCRIPTS[@]}" || return 0
	cp -f "${HUB}/systemd/${FLOWS_UNIT}.service" "${HUB}/systemd/${FLOWS_UNIT}.timer" "${HUB}/systemd/${FLOWS_UNIT}.path" "${UNITS}/"
	systemctl --user daemon-reload
	systemctl --user enable --now "${FLOWS_UNIT}.timer" "${FLOWS_UNIT}.path"
	systemctl --user restart "${FLOWS_UNIT}.timer"
	log "skills: ${FLOWS_UNIT}.timer merges along the branch flows every 2 minutes, locally only; ${FLOWS_UNIT}.path runs it at once for a signed Run now, and the reference-transaction hook flow.py installs nudges it when a source branch moves"
}

skills_current() {
	local units="$1" script unit problem
	for script in "${@:2}"; do
		if cmp -s "${REPO_ROOT}/skills/${script}" "${INSTALLED_SKILLS}/${script}"; then continue; fi
		for unit in ${units}; do
			problem="$(systemctl --user disable --now "${unit}" 2>&1)" || warn "skills: ${unit}: ${problem}"
		done
		warn "skills: ${INSTALLED_SKILLS} holds another ${script} than this tree; run 'make install' to enable ${units}."
		return 1
	done
}

offices_unit() {
	if ! has_systemd; then
		warn "skills: no systemd user session; the office changes signed in the Hierarchy view wait."
		return 0
	fi
	skills_current "${OFFICES_UNIT}.path" "${HOST_SCRIPTS[@]}" || return 0
	cp -f "${HUB}/systemd/${OFFICES_UNIT}.service" "${HUB}/systemd/${OFFICES_UNIT}.path" "${UNITS}/"
	systemctl --user daemon-reload
	systemctl --user enable --now "${OFFICES_UNIT}.path"
	log "skills: ${OFFICES_UNIT}.path runs council.py for the office changes the operator signs in the Hierarchy view"
}

install_all() {
	drained own || return 1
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
	master_units
	flows_units
	offices_unit
	runner_unit
	if ((TOOK_RUNNER)) || runner_enabled; then runner || true; fi
	if ((TOOK_HOOK)); then
		if [[ -f "${HUB}/client/permission_hook.py" ]]; then hook; else warn "skills: run 'make orchestrator-hook' once the Orchestrator is installed"; fi
	fi
	return "${hub}"
}

stop_all() {
	drained || return 1
	if [[ -f "${HUB}/compose.yml" ]] && command -v docker &>/dev/null; then
		docker compose --file "${HUB}/compose.yml" stop || return 1
	fi
	if has_systemd; then
		if ((DRAINED)); then local units=(); else arm_runner; local units=("${RUNNER}"); fi
		systemctl --user stop "${units[@]}" "${OFFICES_UNIT}.path" "${OFFICES_UNIT}.service" "${RESOURCES_UNIT}.timer" "${RESOURCES_UNIT}.service" "${TOKENS_UNIT}.timer" "${TOKENS_UNIT}.service" "${USE_UNIT}.timer" "${USE_UNIT}.service" "${GITHUB_UNIT}.timer" "${GITHUB_UNIT}.service" "${PACKAGES_UNIT}.timer" "${PACKAGES_UNIT}.service" "${OPENPROJECT_UNIT}.timer" "${OPENPROJECT_UNIT}.service" "${MATRIX_UNIT}.timer" "${MATRIX_UNIT}.service" "${CHANNELS_UNIT}.timer" "${CHANNELS_UNIT}.service" "${MAIL_UNIT}.timer" "${MAIL_UNIT}.service" "${AVATARS_UNIT}.timer" "${AVATARS_UNIT}.service" "${BELTS_UNIT}.timer" "${BELTS_UNIT}.service" "${CONNECTIONS_UNIT}.timer" "${CONNECTIONS_UNIT}.service" "${FLOWS_UNIT}.timer" "${FLOWS_UNIT}.path" "${FLOWS_UNIT}.service" &>/dev/null || return 0
	fi
}

start_all() {
	if [[ -f "${HUB}/compose.yml" ]] && command -v docker &>/dev/null; then
		docker compose --file "${HUB}/compose.yml" start || warn "skills: starting the Orchestrator failed"
	fi
	if has_systemd; then
		for unit in "${OFFICES_UNIT}.path" "${RESOURCES_UNIT}.timer" "${TOKENS_UNIT}.timer" "${USE_UNIT}.timer" "${GITHUB_UNIT}.timer" "${PACKAGES_UNIT}.timer" "${OPENPROJECT_UNIT}.timer" "${MATRIX_UNIT}.timer" "${CHANNELS_UNIT}.timer" "${MAIL_UNIT}.timer" "${AVATARS_UNIT}.timer" "${BELTS_UNIT}.timer" "${CONNECTIONS_UNIT}.timer" "${FLOWS_UNIT}.timer" "${FLOWS_UNIT}.path" "${RUNNER}"; do
			if [[ "$(systemctl --user is-enabled "${unit}" 2>/dev/null || true)" == "enabled" ]]; then systemctl --user start "${unit}" || warn "skills: ${unit} did not start; see 'journalctl --user -u ${unit}'"; fi
		done
	fi
}

runner_enabled() {
	has_systemd && [[ "$(systemctl --user is-enabled "${RUNNER}" 2>/dev/null || true)" == "enabled" ]]
}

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

drained() {
	((DRAINED)) && return 0
	if [[ -z "${KVB_INSTALL_DRAIN_PID:-}" ]]; then
		[[ "${1:-}" == own && -f "${HUB}/client/drain.py" ]] || { idle; return; }
		drain set || return 1
		trap 'undrain $?' EXIT
		trap 'exit 1' INT TERM HUP
	fi
	drain wait & wait "$!" || return 1
	DRAINED=1
}

idle() {
	python3 - "${STATE}/runner-job.json" "${STATE}/runner-jobs" <<'PY'
import json, os, sys
from pathlib import Path

def running(path):
    try:
        marker = json.loads(path.read_text(encoding="utf-8"))
        pid, job, task = int(marker["pid"]), marker["job"], marker["task"]
        if pid > 0:
            os.kill(pid, 0)
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return None
    return f"{task}, job {job}" if pid > 0 else None

rows =[found for found in map(running, [Path(sys.argv[1]), *sorted(Path(sys.argv[2]).glob("*.json"))]) if found]
one = len(rows) == 1
if rows:
    sys.exit(f"skills: {'a hub row runs' if one else f'{len(rows)} hub rows run'} ({'; '.join(rows)}): the install would stop the runner and kill {'it' if one else 'them'}; run the install in a terminal once no row runs")
PY
}

runner() {
	drained || return 1
	if ! has_systemd; then
		warn "skills: no systemd user session; the runner is off and approved operator commands wait."
		return 1
	fi
	skills_current "${RUNNER}" "${HOST_SCRIPTS[@]}" || return 1
	runner_unit
	systemctl --user enable "${RUNNER}"
	if ! ((DRAINED)) || [[ "$(systemctl --user is-active "${RUNNER}" 2>/dev/null)" != active ]] || ! drain swap; then systemctl --user restart "${RUNNER}"; fi
	log "skills: the runner service runs the operator commands approved in the Orchestrator ($(systemctl --user is-active "${RUNNER}"))"
	docker_runner_state
}

docker_runner_state() {
	if [[ "$(systemctl show "${DOCKER_RUNNER}" -p User --value 2>/dev/null)" == "${DOCKER_RUNNER_USER}" && "$(systemctl is-active "${DOCKER_RUNNER}" 2>/dev/null)" == "active" ]]; then
		log "skills: ${DOCKER_RUNNER} runs the Docker jobs as User=${DOCKER_RUNNER_USER} on its rootless daemon; make runner-check names its unit step once this install made its code stale"
	else
		warn "skills: ${DOCKER_RUNNER} does not run as ${DOCKER_RUNNER_USER}; Docker jobs (${DOCKER_JOB} rows) stay queued until make runner-check shows every step done"
	fi
}

check_keys() {
	local file="${APPROVERS}/approvers.json"
	if [[ ! -f "${file}" ]]; then
		todo "no pinned passkey: settings, 'Register passkey', then make orchestrator-pin CREDENTIAL=<blob>"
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
	local port door code free
	port="$(port_of "${HUB}/.env")" door="$(principal_port_of "${HUB}/.env")"
	if docker run --rm "${IMAGE}" --help >/dev/null; then ok "image ${IMAGE} imports every module"; else fail "image ${IMAGE} does not start"; fi
	if docker compose --file "${HUB}/compose.yml" ps --status running --services | grep -qx hub; then ok "container running"; else fail "container not running"; fi
	if docker compose --file "${HUB}/compose.yml" logs --tail 200 2>&1 | grep -q Traceback; then
		fail "traceback in the log:"
		docker compose --file "${HUB}/compose.yml" logs --tail 30
	else
		ok "no traceback in the last 200 log lines"
	fi
	if code="$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:${port}/") $(curl -s -o /dev/null -w '%{http_code}' "http://localhost:${door}/")" && [[ "${code}" == "200 404" ]]; then ok "http://localhost:${port}/ answers 200, the principal door http://localhost:${door}/ 404"; else fail "http://localhost:${port}/ and the principal door http://localhost:${door}/ answer ${code}, not 200 404"; fi
	check_keys
	matchers="$(hook_matchers "${SETTINGS}" "${LOCAL_SETTINGS}")"
	if managed_holds; then
		ok "PermissionRequest hook held by the managed settings"
	elif [[ -z "${matchers}" ]]; then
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
	if [[ "$(systemctl --user is-active "${MASTER_APPLY_UNIT}.path" 2>/dev/null)" == "active" ]]; then
		ok "${MASTER_APPLY_UNIT}.path active"
	else
		todo "${MASTER_APPLY_UNIT}.path off: the master cleanup sheet waits for make orchestrator-install"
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
		warn "usage: make orchestrator-pin CREDENTIAL=<blob from 'Register passkey'>"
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

# Exit codes:
#   0  the managed settings scripts/hook-set.js reads (requirement 281) hold the hub client as a hook.
#   1  they do not, or node is missing.
managed_holds() {
	command -v node &>/dev/null && node "${REPO_ROOT}/scripts/hook-set.js" holds "${NAME}/client/permission_hook.py"
}

# Outputs:
#   HOOK_SECONDS  the PermissionRequest wait.
#   HOOK_COMMAND  the client's hook command.
# Exit codes:
#   1  the installed client lacks --bound.
hook_command() {
	local client="${HUB}/client/permission_hook.py"
	if ! grep -qF -- '"--bound"' "${client}"; then
		warn "skills: ${client} predates the closing hooks; run make install first, then make orchestrator-hook"
		exit 1
	fi
	HOOK_SECONDS="$(hook_wait "${STATE}/settings.json" "${HOOK_TIMEOUT}")"
	HOOK_COMMAND="/usr/bin/python3 -E -s \"${client}\" --port $(port_of "${HUB}/.env") --timeout ${HOOK_SECONDS} --approvers \"${APPROVERS}/approvers.json\" --replay \"${APPROVALS}/hook.json\" --bound"
}

hook() {
	local marker="${NAME}/client/permission_hook.py"
	if managed_holds; then
		[[ -f "${SETTINGS}" ]] && cp -p "${SETTINGS}" "${SETTINGS}.before-${NAME}-hook"
		rewrite_hooks "${SETTINGS}" "${marker}"
		log "skills: the managed settings hold the PermissionRequest hook and its closing hooks; dropped them from ${SETTINGS} so none runs twice (copy before: ${SETTINGS}.before-${NAME}-hook)"
		return 0
	fi
	hook_command
	[[ -f "${SETTINGS}" ]] && cp -p "${SETTINGS}" "${SETTINGS}.before-${NAME}-hook"
	rewrite_hooks "${SETTINGS}" "${marker}" "${HOOK_COMMAND}" "$((HOOK_SECONDS + 10))" "${CLOSER_TIMEOUT}"
	log "skills: registered the PermissionRequest hook (wait ${HOOK_SECONDS} s) and its closing hooks in ${SETTINGS} (copy before: ${SETTINGS}.before-${NAME}-hook); restart every Claude Code session to load them"
}

# Param: $1 - settings file the hooks `hook` registers are written into, whatever the managed settings hold,
#   for scripts/managed-hooks.sh to render.
hook_render() {
	[[ -n "${1:-}" ]] || {
		warn "usage: orchestrator.sh hook-render <file>"
		exit 2
	}
	hook_command
	rewrite_hooks "$1" "${NAME}/client/permission_hook.py" "${HOOK_COMMAND}" "$((HOOK_SECONDS + 10))" "${CLOSER_TIMEOUT}"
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
hook-render) hook_render "${2:-}" ;;
idle) idle ;;
drain) if [[ "${2:-}" == clear ]]; then undrain "${3:-0}"; elif [[ "${2:-}" != set || -f "${HUB}/client/drain.py" ]]; then drain "${2:-}"; else exit 3; fi ;;
*)
	warn "usage: orchestrator.sh install | migrate | stop | start | check | pin <blob> | runner | hook | hook-render <file> | idle | drain set|wait|clear [status]"
	exit 2
	;;
esac
