#!/bin/sh
(
	sleep 3
	echo late
	echo survived > "$1"
) &
echo early
