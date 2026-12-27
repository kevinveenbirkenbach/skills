#!/bin/sh
here=$(dirname "$0")
printf '%s\n' "$@" >> "$here/notified.txt"
cat "$here/answer.txt"
