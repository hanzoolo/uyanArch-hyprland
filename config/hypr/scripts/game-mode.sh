#!/usr/bin/env bash
# GAME MODE — fewer compositor effects + the performance power profile.
#   game-mode.sh on | off | toggle | status   (status prints "on" / "off")
#
# `on` records the current values first, in $XDG_RUNTIME_DIR/game-mode.json, and
# `off` puts exactly those back. It deliberately does NOT `hyprctl reload`: a reload
# re-reads the files and would also drop runtime state set by other tools (theme fx
# shaders, monitor layers). The state file lives in the runtime dir, so a reboot
# or re-login (which re-reads the config anyway) always starts with game mode off.
# Used by the Quick Settings tile (hypr/panels/qs.py).
set -uo pipefail
STATE="${XDG_RUNTIME_DIR:-/tmp}/game-mode.json"

opt() {  # opt <name> -> the value as hyprctl keyword wants it
  hyprctl getoption "$1" -j 2>/dev/null | jq -r '
    if has("int") then .int elif has("float") then .float
    elif has("custom") then .custom else .str end'
}

on() {
  [ -s "$STATE" ] && return 0                 # already on: keep the original snapshot
  jq -n --arg anim "$(opt animations:enabled)" --arg blur "$(opt decoration:blur:enabled)" \
        --arg shadow "$(opt decoration:shadow:enabled)" \
        --arg gin "$(opt general:gaps_in)" --arg gout "$(opt general:gaps_out)" \
        --arg ppd "$(powerprofilesctl get 2>/dev/null || echo balanced)" \
        '{anim:$anim, blur:$blur, shadow:$shadow, gin:$gin, gout:$gout, ppd:$ppd}' > "$STATE"
  hyprctl --batch "keyword animations:enabled 0; keyword decoration:blur:enabled 0;\
 keyword decoration:shadow:enabled 0; keyword general:gaps_in 0; keyword general:gaps_out 0" >/dev/null
  powerprofilesctl set performance 2>/dev/null || true
  notify-send -a "Game mode" -t 2500 "Game mode on" "Animations, blur and gaps off · performance" 2>/dev/null || true
}

off() {
  [ -s "$STATE" ] || return 0
  s=$(cat "$STATE")
  g() { jq -r ".$1" <<<"$s"; }
  hyprctl --batch "keyword animations:enabled $(g anim); keyword decoration:blur:enabled $(g blur);\
 keyword decoration:shadow:enabled $(g shadow); keyword general:gaps_in $(g gin);\
 keyword general:gaps_out $(g gout)" >/dev/null
  powerprofilesctl set "$(g ppd)" 2>/dev/null || true
  rm -f -- "$STATE"
  notify-send -a "Game mode" -t 2500 "Game mode off" "Effects and power profile restored" 2>/dev/null || true
}

# A Hyprland reload (monitor-profile on a layout change, a theme apply) re-reads the config and
# brings the effects back while the state file stays: then game mode is no longer really on.
# Drop the stale snapshot so the tile tells the truth. (`off` after that would have restored the
# same config values anyway; the power profile is left as it is.)
stale() { [ -s "$STATE" ] && [ "$(opt animations:enabled)" != 0 ]; }
stale && rm -f -- "$STATE"

case "${1:-status}" in
  on) on ;;
  off) off ;;
  toggle) if [ -s "$STATE" ]; then off; else on; fi ;;
  status) [ -s "$STATE" ] && echo on || echo off ;;
  *) echo "usage: game-mode.sh on|off|toggle|status" >&2; exit 2 ;;
esac
# a change (not a status read) refreshes the bar's Quick Settings logo tooltip
[ "${1:-status}" != status ] && pkill -RTMIN+13 -x waybar 2>/dev/null
exit 0
