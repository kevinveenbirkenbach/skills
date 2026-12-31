#!/bin/sh
case "$1" in
compose) echo box ;;
inspect) echo 41 ;;
logs) exec cat "${HUB_LOG}" ;;
esac
