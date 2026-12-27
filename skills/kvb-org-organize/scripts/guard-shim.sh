#!/bin/sh
{
	IFS= read -r python
	IFS= read -r watch
	IFS= read -r real
	IFS= read -r report
} < "$0.guard"
exec "$python" -I "$watch" guard "$real" "$report" "$@"
