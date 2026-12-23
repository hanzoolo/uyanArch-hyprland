#!/usr/bin/env bash
# Status line for the hyprlock card (see ~/.config/hypr/hyprlock.conf).
#
# Battery is deliberately absent: this machine exposes no BAT* under
# /sys/class/power_supply (only ACAD) -- the old lockscreen widget printed a
# bare "%" forever. See docs/troubleshooting/battery.md.
#
# Glyphs match waybar/scripts/connectivity.sh so the lockscreen reads in the
# same visual language as the bar.
#
# Pure read layer. Called as: lock-status.sh link|power|uptime|kernel|layout
set -uo pipefail

WIFI=$(printf ''); WIRED=$(printf ''); OFF=$(printf '')
PROF=$(printf '');  CLOCK=$(printf ''); CHIP=$(printf '')

case "${1:-}" in
link)
  eth=$(nmcli -t -f TYPE,STATE,CONNECTION dev status 2>/dev/null \
          | awk -F: '$1=="ethernet" && $2=="connected"{print $3; exit}')
  ssid=$(nmcli -t -f ACTIVE,SSID dev wifi 2>/dev/null \
          | awk -F: '$1=="yes"{print $2; exit}')
  # Ethernet is the primary uplink when present (same model as
  # waybar/scripts/connectivity.sh); Wi-Fi is named only when it is primary.
  if   [ -n "$eth" ];  then printf '%s  %s' "$WIRED" "${eth}"
  elif [ -n "$ssid" ]; then printf '%s  %s' "$WIFI" "$ssid"
  else                      printf '%s  offline' "$OFF"
  fi
  ;;
power)
  p=$(powerprofilesctl get 2>/dev/null) || p=""
  printf '%s  %s' "$PROF" "${p:-unknown}"
  ;;
uptime)
  # "up 4 hours, 32 minutes" -> "4h 32m"
  u=$(uptime -p 2>/dev/null | sed -E 's/^up //; s/ ([a-z])[a-z]*/\1/g; s/,//g')
  printf '%s  %s' "$CLOCK" "${u:-?}"
  ;;
kernel)
  printf '%s  %s' "$CHIP" "$(uname -r)"
  ;;
layout)
  # Caps Lock is the thing worth shouting about while typing a password;
  # the input-field's capslock_color carries the same signal in colour.
  for led in /sys/class/leds/*::capslock/brightness; do
    [ -r "$led" ] || continue
    [ "$(cat "$led" 2>/dev/null)" != "0" ] && { printf '  CAPS LOCK'; exit 0; }
  done
  printf ''
  ;;
esac
