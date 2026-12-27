#!/bin/sh
exec 3</dev/stdout
if (exec 4</dev/tty) 2>/dev/null; then
	echo TTY-OPENED
else
	echo NO-TTY
fi
