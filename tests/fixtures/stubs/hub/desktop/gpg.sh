#!/bin/sh
printf 'GPG_TTY=%s WAYLAND_DISPLAY=%s\n' "$(printenv GPG_TTY || echo unset)" "$(printenv WAYLAND_DISPLAY || echo unset)"
