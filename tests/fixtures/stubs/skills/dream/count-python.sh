#!/bin/sh
echo started >> "$0.started"
exec /usr/bin/python3 "$@"
