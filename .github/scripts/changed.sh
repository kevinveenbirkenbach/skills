#!/usr/bin/env bash
# Param: $1 - the new folder that takes each changed file of the checkout under its path
# Param: $2 - a file that goes along
set -euo pipefail
mkdir "$1"
cp "$2" "$1"
git diff --name-only -z | tar -cf - --null -T - | tar -xf - -C "$1"
