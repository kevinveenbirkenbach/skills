#!/bin/sh
for scratch; do :; done
cmp "${scratch}/package-lock.json" "${LOCK}" || exit 9
installed="${scratch}/node_modules/.bin/skills"
mkdir -p "${installed%/*}"
cp "${PROGRAM}" "${installed}"
echo "$1 $2" >"${CALLS}.npm"
