#!/bin/sh
printf '%s\n' "$0" >> "$1"
for _ in $(seq 400); do
	[ -e "$2" ] && exit 0
	sleep 0.05
done
exit 1
