#!/bin/sh
count="$0.count"
case " $* " in
  *" -bsau "*)
    cat >/dev/null
    made=$(( $(cat "$count" 2>/dev/null || echo 0) + 1 ))
    echo "$made" >"$count"
    echo "[GNUPG:] SIG_CREATED D 1 10 00 1700000000 STUB" >&2
    printf -- '-----BEGIN PGP SIGNATURE-----\n\nstub%s\n-----END PGP SIGNATURE-----\n' "$made"
    exit 0
    ;;
  *" --verify "*)
    cat >/dev/null
    if [ "$(cat "$count")" -ge "$(cat "$0.good-after")" ]; then
      echo "[GNUPG:] GOODSIG 44D8F11FD62F878E Stub"
      exit 0
    fi
    echo "[GNUPG:] BADSIG 44D8F11FD62F878E Stub"
    exit 1
    ;;
esac
exit 2
