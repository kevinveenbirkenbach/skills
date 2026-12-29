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
	printf '%s\n' "$named"
}

fetch() {
	local code try silent=""
	for ((try = 1; try <= tries; try++)); do
		code=0
		sudo timeout --kill-after=10 "$seconds" apt-get -o Acquire::Retries=0 -o Debug::Acquire::http=true -o Debug::Acquire::https=true "$@" 2>"$log" || code=$?
		sed -nE '/^([EW]|sudo): /p' "$log" >&2
		silent="$(printf '%s\n' "$silent" "$(unanswered "$code")" | sed '/^$/d' | sort -u)"
		if [ "$code" -eq 0 ]; then
			return
		fi
		echo "apt.sh: try $try of $tries of apt-get $1 ended with $code" >&2
		if [ "$try" -lt "$tries" ]; then
			sleep "$pause"
		fi
	done
	echo "::error::apt-get $1 failed $tries times, at most $seconds seconds each; mirrors that gave no answer or did not finish it: ${silent:-none}" | paste -sd ' ' >&2
	exit 1
}

fetch update -o APT::Update::Error-Mode=any
fetch install --yes --download-only "$@"
sudo apt-get install --yes --no-download "$@"
