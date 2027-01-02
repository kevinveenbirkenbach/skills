#!/bin/sh
trap 'echo hup; exit 7' HUP
echo ready
left=600
while [ "$left" -gt 0 ]; do
	sleep 0.1
	left=$((left - 1))
done
