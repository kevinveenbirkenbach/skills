#!/bin/sh
exec python3 "$(dirname "$(readlink -f "$0")")/gates.py" hook "$(basename "$0")" "$@"
