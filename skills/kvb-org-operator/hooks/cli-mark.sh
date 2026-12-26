# shellcheck shell=bash

_kvb_cli_script="$(cd -- "$(dirname -- "${BASH_SOURCE[0]:-$0}")/../scripts" && pwd)/climark.py" || return 0
_kvb_cli_flag="${XDG_RUNTIME_DIR:-/tmp}/kvb-cli-mark-${UID}-$$"
_kvb_cli_line='^[[:space:]]*([0-9]+)[*]?[[:space:]]+(.*)$'

_kvb_cli_mark() {
	local warned
	if warned=$(printf '%s' "$1" | python3 -I -S "$_kvb_cli_script" mark --directory "$PWD" --pid "$$" 2>/dev/null); then
		mkdir -- "$_kvb_cli_flag" 2>/dev/null
	fi
	[[ -z $warned ]] || printf '%s\n' "$warned" >&2
	return 0
}

_kvb_cli_precmd() {
	local code=$?
	_kvb_cli_next=${HISTCMD-}
	if [[ -d $_kvb_cli_flag ]]; then
		rmdir -- "$_kvb_cli_flag" 2>/dev/null
		python3 -I -S "$_kvb_cli_script" unmark --pid "$$" >/dev/null 2>&1
	fi
	return "$code"
}

_kvb_cli_ps0() {
	local entry
	entry=$(HISTTIMEFORMAT='' builtin history 1) || return 0
	# Trip-wire: a line HISTCONTROL keeps out of the history leaves the previous entry as `history 1`; its number then differs from HISTCMD at the prompt.
	[[ $entry =~ $_kvb_cli_line && ${BASH_REMATCH[1]} == "${_kvb_cli_next-}" ]] || return 0
	_kvb_cli_mark "${BASH_REMATCH[2]}"
}

_kvb_cli_preexec() {
	_kvb_cli_mark "${1:-$3}"
}

if [[ -n ${ZSH_VERSION-} ]]; then
	autoload -Uz add-zsh-hook
	add-zsh-hook preexec _kvb_cli_preexec
	add-zsh-hook precmd _kvb_cli_precmd
elif [[ -n ${BASH_VERSION-} ]]; then
	# Trip-wire: bash has no preexec; PS0 expands once per command line before it runs, its $(...) in a subshell, hence the flag directory.
	# shellcheck disable=SC2016
	[[ ${PS0-} == *_kvb_cli_ps0* ]] || PS0='$(_kvb_cli_ps0)'"${PS0-}"
	[[ ${PROMPT_COMMAND-} == *_kvb_cli_precmd* ]] || PROMPT_COMMAND="_kvb_cli_precmd${PROMPT_COMMAND:+;$PROMPT_COMMAND}"
fi
