# shellcheck shell=sh
if [ -n "${KVB_MODE_PROBE:-}" ] && [ -n "${KVB_MODE_TARGET:-}" ] && [ ! -e "${KVB_MODE_PROBE}" ]; then
	if touch "${KVB_MODE_TARGET}" 2>/dev/null; then
		rm -f "${KVB_MODE_TARGET}"
		printf 'writable\n' 2>/dev/null >"${KVB_MODE_PROBE}"
	else
		printf 'blocked\n' 2>/dev/null >"${KVB_MODE_PROBE}"
	fi
fi
if [ -n "${KVB_MODE_FILE:-}" ] && [ -r "${KVB_MODE_FILE}" ]; then
	read -r KVB_MODE <"${KVB_MODE_FILE}"
	export KVB_MODE
fi
