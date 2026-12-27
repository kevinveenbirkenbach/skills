#!/usr/bin/env bash
# Param: $1 - fs.inotify.max_user_watches, one of the manifest's enum; runs as root as set_inotify through kvb-opscript, which execs it with PATH and LANG alone.
set -euo pipefail
watches="$1"
conf=/etc/sysctl.d/90-inotify-instances.conf
settings=/etc/kvb-operator-scripts/settings.json
case "${watches}" in
524288 | 1048576 | 2097152 | 4194304 | 8388608) ;;
*)
	echo "refused: ${watches} is no watch limit of the manifest's enum" >&2
	exit 2
	;;
esac
printf 'fs.inotify.max_user_watches = %s\nfs.inotify.max_user_instances = 8192\n' "${watches}" >"${conf}"
sysctl --load "${conf}"
user="$(python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["user"])' "${settings}")"
systemctl --user --machine "${user}@.host" reset-failed 'kvb-*.path'
systemctl --user --machine "${user}@.host" start 'kvb-*.path'
