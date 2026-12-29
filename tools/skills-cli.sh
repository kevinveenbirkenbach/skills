#!/usr/bin/env bash
# Param: $@ - the words for the skills program that package-lock.json pins
set -euo pipefail

TOOLS="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if ! command -v npm &>/dev/null; then
	printf '%s\n' "skills: npm not found; install Node.js 22.20 or later first: https://nodejs.org" >&2
	exit 1
fi
mkdir -p "${HOME}/.local/share"
scratch="$(mktemp -d -p "${HOME}/.local/share" kvb-skills-cli.XXXXXX)"
trap 'rm -rf -- "${scratch}"' EXIT
cp "${TOOLS}/package.json" "${TOOLS}/package-lock.json" "${scratch}/"
npm ci --ignore-scripts --no-audit --no-fund --silent --prefix "${scratch}" </dev/null
SKILLS_CLONE_TIMEOUT_MS=900000 "${scratch}/node_modules/.bin/skills" "$@"
