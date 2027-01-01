#!/bin/sh
here=$(dirname "$0")
cat > /dev/null
sleep 600 > /dev/null 2>&1 &
child=$!
printf '%s %s\n' "$$" "$child" > "$here/pids"
echo "first line of the turn"
read -r _ < "$here/go"
kill "$child"
echo "last line of the turn"
