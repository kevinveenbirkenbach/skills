#!/bin/sh
IFS= read -r python < "${0%/*}/../pinned/python"
exec "$python" -E -s -S "${0%/*}/../boot.py" "$@"
