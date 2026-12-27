#!/bin/sh
echo launch >> "$0.launches"
echo "Sandbox: CanCreateUserNamespace() clone() failure: ENOSPC" >&2
sleep 1
exit 1
