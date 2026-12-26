#!/bin/sh
pwd > "$1.cwd"
echo $$ > "$1.tmp"
mv "$1.tmp" "$1"
exec sleep 60
