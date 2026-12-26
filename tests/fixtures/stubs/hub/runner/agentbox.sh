#!/bin/sh
here=$(dirname "$0")
printf '%s\n' "$@" > "$here/agentbox.argv"
cat > "$here/agentbox.stdin"
env | cut -d= -f1 | sort > "$here/agentbox.env"
pwd > "$here/agentbox.cwd"
echo "fake agent ran"
