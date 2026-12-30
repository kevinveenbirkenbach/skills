#!/usr/bin/env bash
# Param: $@ - the options and packages of one apt-get install.
set -euo pipefail

seconds=240
pause=10
tries=3
log="$(mktemp)"
trap 'rm -f -- "$log" "$log.asked" "$log.answered"' EXIT

# Param: $1 - the exit code of the apt-get that wrote the log
unanswered() {
	local named
	sed -n 's/^Host: \([^\r]*\)\r*$/\1/p' "$log" | sort >"$log.asked"
	sed -n 's#^Answer for: [a-z]*://\([^/]*\)/.*#\1#p' "$log" >"$log.answered"
	named="$(
		sort "$log.answered" | comm -23 "$log.asked" -
		sed -n 's#^[EW]: .*https*://\([^/ ]*\).*#\1#p' "$log"
	)"
	if [ -z "$named" ] && [ "$1" -eq 124 ]; then
		named="$(tail -n 1 "$log.answered")"
	fi
	printf '%s\n' "$named" | sed '/^$/d' | sort -u
}

fetch() {
	local code try silent=""
	for ((try = 1; try <= tries; try++)); do
		code=0
		sudo timeout --kill-after=10 "$seconds" apt-get -o Acquire::Retries=0 -o Debug::Acquire::http=true -o Debug::Acquire::https=true "$@" 2>"$log" || code=$?
		sed -nE '/^([EW]|sudo): /p' "$log" >&2
		if [ "$code" -eq 0 ]; then
			return
		fi
		last="$(unanswered "$code")"
		silent="$(printf '%s\n' "$silent" "$last" | sed '/^$/d' | sort -u)"
		echo "apt.sh: try $try of $tries of apt-get $1 ended with $code" >&2
		if [ "$try" -lt "$tries" ]; then
			sleep "$pause"
		fi
	done
	failed="apt-get $1 failed $tries times, at most $seconds seconds each; mirrors that gave no answer or did not finish it: $(printf '%s\n' "${silent:-none}" | paste -sd ' ')"
	return 1
}

# Param: $@ - the options and packages of one apt-get install.
origins() {
	local uris uri list
	uris="$(apt-get install --yes --print-uris "$@")" || return 1
	while read -r uri; do
		case "$uri" in
		http://* | https://*)
			uri="${uri#*://}"
			printf '%s\n' "${uri%%/*}"
			;;
		mirror+file:/*)
			list="${uri#mirror+file:}"
			until [ -f "$list" ] || [ "$list" = / ]; do list="$(dirname -- "$list")"; done
			sed -n 's#^[[:space:]]*https*://\([^/[:space:]]*\).*#\1#p' "$list" || return 1
			;;
		*) return 1 ;;
		esac
	done < <(sed -n "s/^'\([^']*\)'.*/\1/p" <<<"$uris")
}

# Param: $@ - the options and packages of one apt-get install.
spared() {
	local needed
	[ -n "$last" ] && needed="$(origins "$@")" && [ -z "$(comm -12 <(printf '%s\n' "$last") <(sort -u <<<"$needed"))" ]
}

if ! fetch update -o APT::Update::Error-Mode=any; then
	spared "$@" || {
		echo "::error::$failed" >&2
		exit 1
	}
	echo "::warning::$failed; no package comes from them" >&2
fi
fetch install --yes --download-only "$@" || {
	echo "::error::$failed" >&2
	exit 1
}
sudo apt-get install --yes --no-download "$@"
