#!/usr/bin/env bash
#
# Args:
#   HOME: environment; quality is $HOME/.nix-profile/bin/quality, and its
#       vulnerability database goes where quality looks for it by itself.
#
# Exit codes:
#   0 loaded, any other: the exit code of the command that failed.
set -euo pipefail

quality="${HOME:?HOME is not set}/.nix-profile/bin/quality"
version="$("${quality}" --version)"
work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT
git -c advice.detachedHead=false clone --quiet --depth 1 --branch "v${version#quality }" \
	https://github.com/infinito-nexus/quality "${work}/quality"
# Exception: ghcr.io sends every download on to a host a cloud session may not reach; mirror.gcr.io, Trivy's own mirror, serves it itself.
sed -i 's#ghcr\.io/aquasecurity/#mirror.gcr.io/aquasec/#' "${work}/quality/rules/tools.yml"
"${quality}" db update --rules "${work}/quality/rules"
