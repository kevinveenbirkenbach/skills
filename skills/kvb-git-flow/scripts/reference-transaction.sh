#!/bin/sh
KVB_GIT_FLOW=nudge # nocheck: coding.shell-lint -- SC2034: unread on purpose, the mark flow.py HOOK_MARK finds in an installed hook
[ "$1" = committed ] || exit 0
sources="$(git rev-parse --git-common-dir)/kvb-git-flow-sources"
[ -f "$sources" ] || exit 0
moved=
while read -r _old _new ref; do
	case "$ref" in
	refs/heads/*) grep -qxF -- "${ref#refs/heads/}" "$sources" && moved=1 ;;
	esac
done
[ -n "$moved" ] && systemctl --user start --no-block kvb-orchestrator-flows.service >/dev/null 2>&1
exit 0
