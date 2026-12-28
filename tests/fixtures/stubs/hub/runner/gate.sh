#!/bin/sh
# Holds a command until the file $1 is there; it ends when its folder is gone.
while [ -e "$0" ] && [ ! -e "$1" ]; do
	sleep 0.1
done
