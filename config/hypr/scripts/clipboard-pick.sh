#!/usr/bin/env bash
# Clipboard history picker (cliphist + rofi), the same line the old drawer menu ran.
# Used by the Quick Settings "Clipboard" tile; SUPER+V stays the main trigger.
set -uo pipefail
cliphist list | rofi -dmenu -no-show-icons -p Clipboard -no-custom -display-columns 2 \
  | cliphist decode | wl-copy
