#!/usr/bin/env bash
# Param: $@ - as apt-get takes them; its requests go to stderr as with Debug::Acquire::http, to answers.example and to one more host
#             named after the verb.
# Environment:
#   silent      a file beside it, "<verb> <n> <how>" per line: the first n calls of update or of a download whose own mirror fails;
#               how is waits, for good, trickles, which begins an answer and waits then, or gives-up, after which an update ends with 0 unless its errors count in any mode.
#   origin      a file beside it, the address the lists of this computer name for every package; without it they name none.
#   calls       a file beside it, one line per call but for --print-uris.
#   downloaded  a file beside it, the packages of the last download; one asked for without --no-install-recommends brings a recommended one.
#   installed   a file beside it, the packages an install found there.
set -euo pipefail
here="$(dirname -- "$0")"
while [ "$1" = -o ]; do shift 2; done
packages=()
for word in "${@:2}"; do
	case "$word" in
	-*) ;;
	*) packages+=("$word") ;;
	esac
done
if [[ " $* " == *" --print-uris "* ]]; then
	origin="$(cat "$here/origin")" || exit 100
	for package in "${packages[@]}"; do echo "'$origin/$package.deb' $package.deb 1 SHA256:0"; done
	exit 0
fi
echo "$*" >>"$here/calls"
if [ "$1" = install ] && [[ " $* " == *" --no-download "* ]]; then
	for package in "${packages[@]}"; do grep -qx -- "$package" "$here/downloaded" || exit 100; done
	cp -- "$here/downloaded" "$here/installed"
	exit 0
fi
printf 'GET /ubuntu/dists/noble/InRelease HTTP/1.1\r\nHost: answers.example\r\n\r\n\nAnswer for: http://answers.example/ubuntu/dists/noble/InRelease\nHTTP/1.1 200 OK\r\n' >&2
port=3128
asked() { printf 'GET /ubuntu/dists/noble/%s HTTP/1.1\r\nHost: %s.example:%s\r\n\r\n\n' "$1" "$1" "$port" >&2; }
answered() { printf 'Answer for: http://%s.example:%s/ubuntu/dists/noble/%s\nHTTP/1.1 200 OK\r\n' "$1" "$port" "$1" >&2; }
asked "$1"
read -r count how < <(sed -n "s/^$1 //p" "$here/silent")
if [ "$(grep -c "^$1" "$here/calls")" -le "$count" ]; then
	if [ "$how" = trickles ]; then answered "$1"; fi
	if [ "$how" != gives-up ]; then exec tail -f /dev/null; fi
	echo "W: Failed to fetch http://$1.example:$port/ubuntu/dists/noble/$1  Connection timed out" >&2
	if [ "$1" = update ] && [[ "$*" != *" APT::Update::Error-Mode=any"* ]]; then exit 0; fi
	exit 100
fi
answered "$1"
if [ "$1" = install ]; then
	printf '%s\n' "${packages[@]}" >"$here/downloaded"
	if [[ " $* " != *" --no-install-recommends "* ]]; then echo recommended >>"$here/downloaded"; fi
fi
