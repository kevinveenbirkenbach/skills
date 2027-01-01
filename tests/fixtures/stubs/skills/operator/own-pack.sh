#!/bin/sh
touch "$0.ran"
exec git-upload-pack "$@"
