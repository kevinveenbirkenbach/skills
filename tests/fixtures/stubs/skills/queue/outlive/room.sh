#!/usr/bin/env sh
# Param: $1 a folder nothing in this room can write to; rest: the command to run there
mount --bind "$1" "$1" && mount -o remount,bind,ro "$1" && shift && exec "$@"
