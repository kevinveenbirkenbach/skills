#!/usr/bin/env bash
for at in $(seq 1 60); do
  echo x >"$1/Default/late$at"
  sleep 0.005
done
