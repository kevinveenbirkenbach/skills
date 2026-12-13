#!/bin/sh
for arg in "$@"; do
  case "$arg" in
  --ask-become-pass) echo "ansible: no terminal for --ask-become-pass" >&2; exit 2 ;;
  --become-password-file=*) answer=$("${arg#--become-password-file=}") || exit 3 ;;
  esac
done
[ "$answer" = "$DESKTOP_STUB_SECRET" ] || { echo "ansible: become failed" >&2; exit 4; }
echo "ansible: became root"
