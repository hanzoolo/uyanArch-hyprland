#!/bin/bash
# Change the wallpaper — SUPER+ALT+W (next) and SUPER+ALT+SHIFT+W (previous).
#   wallpaper.sh [next|prev]
# Steps through the current Look's wallpapers: its folders plus any ticked files
# (else every image in ~/Pictures/Wallpapers). The lock screen follows unless it has
# its own timer. The logic, and the timer daemon, live in controlpanel/rotate.py.
exec python3 "$HOME/.config/controlpanel/rotate.py" "${1:-next}"
