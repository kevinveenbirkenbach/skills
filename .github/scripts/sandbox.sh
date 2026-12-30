#!/usr/bin/env bash
set -euo pipefail

switch=/proc/sys/kernel/apparmor_restrict_unprivileged_userns
if [ -e "$switch" ]; then
	sudo sysctl --write kernel.apparmor_restrict_unprivileged_userns=0
fi
export KVB_SANDBOX_PROOF=1
exec python3 -m pytest -v -p no:cacheprovider tests/test_row_verdict.py -k sandbox_keeps_the_folder_read_only
