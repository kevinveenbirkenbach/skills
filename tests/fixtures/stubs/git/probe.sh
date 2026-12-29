#!/bin/sh
echo started >>"$(/usr/bin/dirname "$(/usr/bin/readlink -f "$0")")/started"
