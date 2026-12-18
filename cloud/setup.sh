#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 || ! "$1" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
	printf '%s\n' 'usage: setup.sh vX.Y.Z' \
		'  Prints the one-line setup script of the claude.ai cloud environment swarm, pinned to that signed release tag.' \
		'  A branch or any other ref is refused: a pushed commit never reaches a cloud session before the pin moves.' >&2
	exit 2
fi
dollar='$'
printf 'skills="%s(mktemp -d)" && git clone --quiet --depth 1 --branch %s https://github.com/kevinveenbirkenbach/skills.git "%sskills" && make -C "%sskills" cloud REPO="%sPWD"\n' "${dollar}" "$1" "${dollar}" "${dollar}" "${dollar}"
