#!/bin/sh
cd "$FROM" && "$PYTHON" "$QUICKCHECK" --json --repo "$ASKED" >"$ANSWER"
exit 1
