#!/usr/bin/env bash
# Render the skills from skills-lock.json and copy them into TARGET.
# TARGET defaults to $HOME (global install); pass a project root to
# equip that project. Skills land in <TARGET>/.agents/skills and are
# mirrored to <TARGET>/.claude/skills. A project install links every skill
# the global install in $HOME already holds to that copy instead.
# Param: $1 - --portable copies the skills of cloud/plugin/portable.json alone, without a hook, service or setting.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
TARGET="${TARGET:-${HOME}}"
portable=0
case "${1:-}" in
"") ;;
--portable) portable=1 ;;
*)
	printf 'usage: [TARGET=DIR] install.sh [--portable]\n' >&2
	exit 2
	;;
esac

log() { printf '%s\n' "$*"; }
warn() { printf '%s\n' "$*" >&2; }

if [[ ! -d "${TARGET}" ]]; then
	warn "skills: TARGET does not exist: ${TARGET}"
	exit 2
fi
if [[ "${TARGET}" != /* ]]; then TARGET="$(CDPATH="" cd -- "${TARGET}" && pwd)"; fi

restore_locked() {
	"${REPO_ROOT}/tools/skills-cli.sh" experimental_install --frozen-lockfile
	if [[ ! -d .agents/skills ]]; then
		warn "skills: ${REPO_ROOT}/.agents/skills not found after install."
		exit 1
	fi
}
if ((portable)); then
	cd "${REPO_ROOT}"
	restore_locked
	exec python3 -I "${REPO_ROOT}/cloud/plugin/build.py" --root "${REPO_ROOT}" install --third "${REPO_ROOT}/.agents/skills" --target "${TARGET}"
fi

council_root="${REPO_ROOT}/skills/kvb-org-organize/scripts/councilroot.py"
has_user_systemd() { command -v systemctl &>/dev/null && systemctl --user show-environment &>/dev/null; }
resume_units() {
	bash "${REPO_ROOT}/scripts/orchestrator.sh" start || true
	if has_user_systemd; then systemctl --user start kvb-org-queue-cleanup.timer kvb-org-queue-cleanup.path kvb-schedules.path kvb-schedules.timer kvb-orchestrator-tend.timer kvb-orchestrator-merge.timer kvb-memory-history.timer kvb-memory-copy.timer kvb-trivy-database.timer || true; fi
}
# Args: extra councilroot.py migrate arguments. Returns its exit code; on 3
# or 5 every file it left behind or kept beside its namesake is named on stderr.
migrate_council() {
	local report code=0
	report="$(python3 "${council_root}" migrate "$@")" || code=$?
	log "${report}"
	if ((code == 3 || code == 5)); then
		warn "skills: the council root migration left these files in the earlier root or beside their namesakes; merge them by hand, the install exits 1 at the end:"
		grep -E '^(unmoved|conflict|kept) ' <<<"${report}" | sed 's/^/skills:   /' >&2 || true
	fi
	return "${code}"
}
status=0
if [[ "${TARGET}" == "${HOME}" ]]; then
	export KVB_INSTALL_DRAIN_PID=$$
	drain=0
	bash "${REPO_ROOT}/scripts/orchestrator.sh" drain set || drain=$?
	if ((drain == 3)); then
		unset KVB_INSTALL_DRAIN_PID
		bash "${REPO_ROOT}/scripts/orchestrator.sh" idle || exit 1
	elif ((drain != 0)); then
		exit 1
	else
		trap 'code=$?; bash "${REPO_ROOT}/scripts/orchestrator.sh" drain clear "${code}"' EXIT
		trap 'exit 1' INT TERM HUP
		bash "${REPO_ROOT}/scripts/orchestrator.sh" drain wait & wait "$!" || exit 1
	fi
	if ! python3 "${council_root}" preflight; then
		warn "skills: install refused before copying anything; the installed skills keep the earlier council root until the reasons above are gone."
		exit 1
	fi
fi
watch="${REPO_ROOT}/skills/kvb-org-organize/scripts/watch.py"
if [[ -f "${watch}" ]] && ! python3 -I "${watch}" preflight; then
	warn "skills: add the keys above to the agents council config first; the new hooks and queue.py refuse to run without them"
	exit 2
fi

cd "${REPO_ROOT}"
src="${REPO_ROOT}/.agents/skills"
locked=()
while IFS= read -r name; do
	locked+=(! -name "${name}")
done < <(python3 -I -c 'import json, sys; print("\n".join(json.load(open(sys.argv[1]))["skills"]))' skills-lock.json)
if [[ -d "${src}" ]]; then
	find "${src}" -mindepth 1 -maxdepth 1 "${locked[@]}" -exec rm -rf {} +
fi
log "skills: restoring from skills-lock.json..."
restore_locked

if [[ -d "${REPO_ROOT}/skills" ]]; then
	log "skills: adding first-party skills from skills/..."
	cp -a "${REPO_ROOT}/skills/." "${src}/"
fi

if [[ "${TARGET}" == "${HOME}" ]]; then
	install -d -m 0700 "$(python3 "${council_root}" durable)"
	if has_user_systemd; then
		systemctl --user stop kvb-org-queue-cleanup.path kvb-org-queue-cleanup.timer kvb-org-queue-cleanup.service kvb-schedules.path kvb-schedules.timer kvb-schedules.service kvb-orchestrator-tend.timer kvb-orchestrator-tend.service kvb-orchestrator-merge.timer kvb-orchestrator-merge.service kvb-memory-history.timer kvb-memory-history.service kvb-memory-copy.timer kvb-memory-copy.service kvb-trivy-database.timer kvb-trivy-database.service &>/dev/null || true
	fi
	if ! bash "${REPO_ROOT}/scripts/orchestrator.sh" stop; then
		resume_units
		warn "skills: install refused before copying anything: the Orchestrator did not stop."
		exit 1
	fi
	moved=0
	migrate_council || moved=$?
	marker="$(python3 "${council_root}" durable)/migrate.started"
	if [[ -e "${marker}" ]]; then
		warn "skills: the council root migration stopped halfway (exit ${moved}): ${marker} exists; the install copies the new skills so they read the new root and exits 1 at the end; 'python3 ${council_root} migrate --catch-up' finishes the move and removes ${marker}."
		status=1
	elif ((moved == 3 || moved == 5)); then
		status=1
	elif ((moved != 0)); then
		resume_units
		warn "skills: install refused before copying anything: the council root migration failed (exit ${moved}); run the install again once the reasons above are gone."
		exit 1
	fi
	if ! python3 -I "${REPO_ROOT}/skills/kvb-code-review/scripts/review_store.py" migrate; then
		resume_units
		warn "skills: install refused before copying anything: the review store migration failed; run the install again once the reason above is gone."
		exit 1
	fi
	if ! python3 -I "${REPO_ROOT}/skills/kvb-code-review/scripts/review_table.py" --settings "${HOME}/.local/state/kvb-orchestrator/settings.json"; then
		warn "skills: the review models of before could not be compared with the routing matrix, for the reason above; the install goes on."
		status=1
	fi
fi

for root in .agents/skills .claude/skills; do
	dst="${TARGET}/${root}"
	log "skills: copying -> ${dst}"
	mkdir -p "${dst}"
	for skill in "${src}"/*; do
		rm -rf "${dst:?}/${skill##*/}"
	done
	cp -a "${src}/." "${dst}/"
	find -H "${dst}" \( -name __pycache__ -o -name '*.py[co]' \) -prune -exec rm -rf {} +
	if [[ ! "${TARGET}" -ef "${HOME}" ]]; then
		log "skills: linking in ${dst} what ${HOME}/${root} already holds"
		for skill in "${dst}"/*; do
			global="${HOME}/${root}/${skill##*/}"
			if [[ -e "${global}" ]]; then
				rm -rf "${skill}"
				ln -s "${global}" "${skill}"
			fi
		done
	fi
done

if [[ "${TARGET}" == "${HOME}" ]]; then
	caught=0
	migrate_council --catch-up || caught=$?
	if ((caught != 0)); then
		status=1
	fi
	if ((caught != 0 && caught != 3 && caught != 5)); then
		warn "skills: the catch-up council root migration failed (exit ${caught}); what the old skills wrote during the install stays in the earlier root until 'python3 ${council_root} migrate --catch-up' succeeds."
	fi
fi

config="${AGENTS_COUNCIL_CONFIG:-${HOME}/.claude/agents-council/config.json}"
shipped="${REPO_ROOT}/skills/kvb-org-organize/config.default.json"
if [[ -f "${shipped}" && ! -e "${config}" && ! -L "${config}" ]]; then
	[[ -d "$(dirname -- "${config}")" ]] || install -d -m 0700 "$(dirname -- "${config}")"
	if (umask 077 && set -o noclobber && cat -- "${shipped}" >"${config}") 2>/dev/null; then
		log "skills: wrote the shipped agents council config to ${config}"
	else
		warn "skills: kept ${config}, which appeared while the install wrote the shipped default"
	fi
fi

settings="${TARGET}/.claude/settings.local.json"
if command -v node &>/dev/null; then
	log "skills: auto-enabling caveman + ponytail plugins in ${settings}"
	node "${REPO_ROOT}/scripts/enable-plugins.js" "${settings}"
	if [[ "${TARGET}" -ef "${HOME}" ]]; then
		node "${REPO_ROOT}/scripts/council-deny.js" "${HOME}/.claude/settings.json"
		while IFS= read -r project; do
			log "skills: refreshing the hooks of ${project}"
			node "${REPO_ROOT}/scripts/enable-plugins.js" "${project}"
		done < <(node "${REPO_ROOT}/scripts/hook-set.js" projects "${HOME}/.claude.json")
	fi
else
	warn "skills: node not found; skipped auto-enabling caveman/ponytail plugins."
fi

if [[ "${TARGET}" == "${HOME}" ]]; then
	if has_user_systemd; then
		log "skills: installing the kvb-dream notification timer (off until switched on in the hub's Schedules tab), the kvb-org-queue-cleanup rounds, the kvb-schedules reconciler, the kvb-ci-tend timers, the history of the agents' notes and the timer that keeps trivy's database fresh"
		units="${HOME}/.config/systemd/user"
		mkdir -p "${units}"
		cp -f "${REPO_ROOT}/skills/kvb-dream/systemd/kvb-dream-notify.service" "${REPO_ROOT}/skills/kvb-dream/systemd/kvb-dream-notify.timer" "${units}/"
		cp -f "${REPO_ROOT}/skills/kvb-dream/systemd/kvb-memory-"{history,copy}.{service,timer} "${units}/"
		cp -f "${REPO_ROOT}/skills/kvb-org-queue-cleanup/systemd/kvb-org-queue-cleanup."{service,timer,path} "${units}/"
		cp -f "${REPO_ROOT}/skills/kvb-org-organize/systemd/kvb-schedules."{service,timer,path} "${units}/"
		cp -f "${REPO_ROOT}/skills/kvb-ci-tend/systemd/kvb-orchestrator-"{tend,merge}.{service,timer} "${units}/"
		cp -f "${REPO_ROOT}/skills/kvb-check-security/systemd/kvb-trivy-database."{service,timer} "${units}/"
		systemctl --user daemon-reload
		systemctl --user enable --now kvb-org-queue-cleanup.timer kvb-org-queue-cleanup.path kvb-schedules.path kvb-schedules.timer kvb-orchestrator-tend.timer kvb-orchestrator-merge.timer kvb-memory-history.timer kvb-memory-copy.timer kvb-trivy-database.timer
		systemctl --user start kvb-schedules.service || warn "skills: the first kvb-schedules round failed; its timer retries in 5 minutes."
	else
		warn "skills: no systemd user session; skipped the kvb-dream notification timer, the kvb-org-queue-cleanup rounds, the kvb-schedules reconciler, the kvb-ci-tend timers, the history of the agents' notes and the timer that keeps trivy's database fresh."
	fi
	bash "${REPO_ROOT}/scripts/agent-scopes.sh" install || warn "skills: the claude-scope launcher and agents.slice stay uninstalled (see above)."
	if command -v docker &>/dev/null; then
		if ! bash "${REPO_ROOT}/scripts/orchestrator.sh" install; then
			warn "skills: the Orchestrator is down or partly installed; run 'bash scripts/orchestrator.sh install' once the reasons above are gone."
			status=1
		fi
		bash "${REPO_ROOT}/scripts/orchestrator.sh" runner || true
		if command -v node &>/dev/null && ! bash "${REPO_ROOT}/scripts/managed-hooks.sh" "${HOME}/.local/state/kvb-managed-settings"; then
			warn "skills: the managed settings stay unrendered (see above); the must-have hooks keep running from the user settings."
		fi
	else
		warn "skills: docker not found; skipped the Orchestrator."
	fi
	if ! bash "${REPO_ROOT}/scripts/tokeneconomizer.sh" "${REPO_ROOT}/plugins-lock.json" "${HOME}/Repositories/github.com/microsoft/TokenEconomizer"; then
		warn "skills: TokenEconomizer is not installed on its pin (see above); make install again once that is fixed."
		status=1
	fi
	if ! graph_have="$(ulimit -c 0; "${HOME}/.local/bin/codebase-memory-mcp" --version 2>/dev/null)"; then
		graph_have=""
	fi
	graph_have="${graph_have##* }"
	if ! graph_latest="$(curl -fsSL --proto '=https' https://api.github.com/repos/DeusData/codebase-memory-mcp/releases/latest 2>/dev/null | python3 -c 'import json, sys; print(json.load(sys.stdin)["tag_name"].removeprefix("v"))' 2>/dev/null)"; then
		graph_latest=""
	fi
	graph_installer_commit="297cc707df4ec53f54e3abfe4e73713f545602a4"
	graph_installer_sha256="7fa626742d095953814fd3aa97fdb6fb8ea0543af91ed16efd49a294e4735f52"
	graph_installer="$(mktemp)"
	if [[ -n "${graph_have}" && "${graph_have}" == "${graph_latest}" ]]; then
		log "skills: codebase-memory-mcp ${graph_have} is the latest release; skipped its download and reinstall"
	elif log "skills: installing or updating the codebase-memory-mcp code graph for every detected agent" && ! { curl -fsSL --proto '=https' -o "${graph_installer}" "https://raw.githubusercontent.com/DeusData/codebase-memory-mcp/${graph_installer_commit}/install.sh" && echo "${graph_installer_sha256}  ${graph_installer}" | sha256sum -c --quiet - && bash "${graph_installer}"; }; then
		warn "skills: the codebase-memory-mcp installer failed or does not match its pinned sha256; the code graph keeps its previous setup."
	fi
	rm -f "${graph_installer}"
	if command -v node &>/dev/null; then
		node "${REPO_ROOT}/scripts/graph-hooks.js" "${HOME}/.claude/settings.json" || warn "skills: the codebase-memory-mcp hooks keep the installer's matchers."
	fi
	if (ulimit -c 0; codebase-memory-mcp config set auto_index false); then
		log "skills: daemon auto_index off; the kvb-agent-optimize graph.py hook indexes every git root a session touches, the session root included, through its size and memory gates"
	else
		warn "skills: codebase-memory-mcp is not runnable from PATH; the code graph stays off (see kvb-agent-optimize)."
	fi
	graph_config="${XDG_CONFIG_HOME:-${HOME}/.config}/kvb-code-graph/config.json"
	graph_settings=""
	if [[ -f "${graph_config}" ]]; then
		graph_settings="$(<"${graph_config}")"
	fi
	if [[ "${graph_settings}" != *'"queue_file_threshold"'* || "${graph_settings}" != *'"queue_task"'* ]]; then
		warn "skills: kvb-code-graph: no config at ${graph_config} with queue_file_threshold and queue_task; the graph.py hook indexes nothing until the operator sets both (see kvb-agent-optimize)."
	fi
	graph_row=0
	python3 -I "${REPO_ROOT}/skills/kvb-org-organize/scripts/schedules.py" check code-graph >/dev/null || graph_row=$?
	if ((graph_row == 3)); then
		log "skills: kvb-code-graph.service stays off: its row is switched off in the hub's Schedules tab"
	elif command -v systemctl &>/dev/null && systemctl --user show-environment &>/dev/null && [[ -x "${HOME}/.local/bin/codebase-memory-mcp" ]]; then
		log "skills: enabling kvb-code-graph.service, which keeps a permanent codebase-memory-mcp daemon so every graph stays watched"
		mkdir -p "${HOME}/.config/systemd/user"
		cp -f "${REPO_ROOT}/skills/kvb-agent-optimize/systemd/kvb-code-graph.service" "${HOME}/.config/systemd/user/"
		systemctl --user daemon-reload
		systemctl --user try-restart kvb-code-graph.service || true
		if ! systemctl --user enable --now kvb-code-graph.service; then
			systemctl --user enable kvb-code-graph.service || true
			log "skills: kvb-code-graph.service enabled; it did not start now and takes effect at next login."
		fi
	else
		warn "skills: no systemd user session or no ~/.local/bin/codebase-memory-mcp; graphs keep their watch only while a session runs."
	fi
	if command -v medusa &>/dev/null; then
		log "skills: the MEDUSA security scanner is installed"
	elif medusa_home="${HOME}/.local/share/kvb-medusa" && mkdir -p "${HOME}/.local/bin" && python3 -m venv --clear "${medusa_home}" && "${medusa_home}/bin/pip" install --quiet --require-hashes --only-binary=:all: --requirement "${REPO_ROOT}/skills/kvb-check-security/scripts/cloud/medusa.txt" && ln -sf "${medusa_home}/bin/medusa" "${HOME}/.local/bin/medusa"; then
		log "skills: installed the MEDUSA security scanner for kvb-check-security"
	else
		warn "skills: the MEDUSA install failed; kvb-check-security reviews by hand."
	fi
	lizard_pin="lizard==1.24.1"
	if command -v lizard &>/dev/null; then
		log "skills: lizard is installed"
	elif ! command -v pipx &>/dev/null; then
		warn "skills: pipx not found; install lizard with 'pipx install ${lizard_pin}'. Until then principles.py fails on every change it would read."
	elif pipx install "${lizard_pin}"; then
		log "skills: installed ${lizard_pin} for the principles.py complexity hits"
	else
		warn "skills: the lizard install failed; principles.py fails on every change it would read."
	fi
	jscpd_tools="${HOME}/.local/share/kvb-skills-tools"
	if command -v jscpd &>/dev/null; then
		log "skills: jscpd is installed"
	elif ! command -v npm &>/dev/null; then
		warn "skills: npm not found; install jscpd with 'npm ci --prefix ${jscpd_tools}' from a copy of ${REPO_ROOT}/tools and link ${jscpd_tools}/node_modules/.bin/jscpd into PATH. Until then principles.py fails on every change."
	elif mkdir -p "${jscpd_tools}" "${HOME}/.local/bin" && cp -f "${REPO_ROOT}/tools/package.json" "${REPO_ROOT}/tools/package-lock.json" "${jscpd_tools}/" && npm ci --ignore-scripts --prefix "${jscpd_tools}" && ln -sf "${jscpd_tools}/node_modules/.bin/jscpd" "${HOME}/.local/bin/jscpd"; then
		log "skills: installed the lockfile-pinned jscpd into ~/.local/bin for the principles.py clone hits"
	else
		warn "skills: the jscpd install failed; principles.py fails on every change."
	fi
fi

log "skills: done. Restart your agent to load the skills."
exit "${status}"
