#!/bin/sh
mkdir -p "$(dirname -- "$AGENTS_COUNCIL_CONFIG")"
echo '{"mine": true}' > "$AGENTS_COUNCIL_CONFIG"
exec /usr/bin/install "$@"
