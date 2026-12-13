#!/bin/bash
echo old
# shellcheck disable=SC2086 # nocheck: clean.tool-pragma -- comments.py test input: a directive line must count as a directive
echo "#not a comment" $X
