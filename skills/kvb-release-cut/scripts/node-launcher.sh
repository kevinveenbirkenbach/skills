#!/bin/sh
IFS= read -r node < "${0%/*}/../pinned/node"
exec "$node" "$@"
