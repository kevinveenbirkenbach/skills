#!/usr/bin/env bash
set -euo pipefail
[[ -x "${VENV}/bin/python" ]] || python3 -m venv "${VENV}"
