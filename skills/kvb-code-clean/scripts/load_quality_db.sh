#!/usr/bin/env bash
#
# Args:
#   HOME: environment; quality is $HOME/.nix-profile/bin/quality, and its
#       vulnerability database goes where quality looks for it by itself.
#
# Exit codes:
#   0 loaded, any other: the exit code of the command that failed.
set -euo pipefail

quality="$(readlink -f "${HOME:?HOME is not set}/.nix-profile/bin/quality")"
rules=("${quality%/bin/quality}"/lib/python*/site-packages/quality/rules)
work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT
cp -R "${rules[0]}" "${work}/rules"
chmod -R u+w "${work}/rules"
# Exception: ghcr.io sends every download on to a host a cloud session may not reach; mirror.gcr.io, Trivy's own mirror, serves it itself.
sed 's#ghcr\.io/aquasecurity/#mirror.gcr.io/aquasec/#' "${rules[0]}/tools.yml" >"${work}/rules/tools.yml"
"${quality}" db update --rules "${work}/rules"
