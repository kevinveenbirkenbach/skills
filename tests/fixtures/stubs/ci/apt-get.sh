#!/usr/bin/env bash
# Param: $@ - as apt-get takes them; its requests go to stderr as with Debug::Acquire::http, to answers.example and to one more host
#             named after the verb.
# Environment:
#   silent  a file beside it, "<verb> <n> <how>" per line: the first n calls of update or of a download whose own mirror fails;
#           how is waits, for good, trickles, which begins an answer and waits then, or gives-up, after which an update ends with 0 unless its errors count in any mode.
#   calls   a file beside it, one line per call.
set -euo pipefail
here="$(dirname -- "$0")"
while [ "$1" = -o ]; do shift 2; done
echo "$*" >>"$here/calls"
if [ "$1" = install ] && [[ " $* " == *" --no-download "* ]]; then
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
