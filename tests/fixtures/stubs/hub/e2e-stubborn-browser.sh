#!/bin/sh
echo $$ >"$0.pid"
trap '' TERM
cat "$0.banner" >&2
if [ "$(cat "$0.banner")" = exit ]; then
  exit 3
fi
while :; do
  sleep 0.1
done
