#!/usr/bin/env bash
# Environment:
#   ROW_PLACE  what the row says it waits for.
#   ROW_SIGNS  a directory: the row says it again once `again` is there, goes
#              on once `on` is and ends once `end` is.
set -euo pipefail

sign() {
	until [[ -e "${ROW_SIGNS:?}/$1" ]]; do sleep 0.05; done
}

echo start
echo "KVB-WAITS ${ROW_PLACE:?}"
sign again
printf 'KVB-'
sleep 0.3
printf 'WAITS %s\n' "${ROW_PLACE}"
sign on
echo uploading
sign end
