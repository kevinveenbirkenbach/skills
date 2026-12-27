#!/bin/sh
trap 'echo hup; exit 7' HUP
echo ready
while :; do
	sleep 0.1
done
