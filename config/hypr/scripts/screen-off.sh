#!/usr/bin/env bash
# Turn the screens off now (SUPER+SHIFT+L). Any key or mouse movement wakes them.
#
# Why not just `hyprctl dispatch dpms off`: with misc:key_press_enables_dpms on,
# Hyprland 0.56.2 wakes the screens on *every* key event, releases and modifier
# changes included (InputManager.cpp, keyboard key/modifiers listeners). Letting
# go of SUPER / SHIFT / L after the screens went off turned them straight back
# on, so the bind took two tries. (The old `sleep 0.5` worked only if all three
# keys were up within half a second.)
#
# So: switch key/mouse wake off, turn the screens off at once, wait GRACE
# seconds for the chord to be released, then switch wake back on as it was.
# Nobody in this session can read held keys (no `input` group), hence a timer.
set -uo pipefail

GRACE=1.5

# A second press inside the grace window must not run: it would read "wake
# off" as the original setting and leave key wake off for good.
exec 9>"${XDG_RUNTIME_DIR:-/tmp}/screen-off.lock"
flock -n 9 || exit 0

opt() { hyprctl getoption "misc:$1" -j 2>/dev/null | jq -r '.int // 1' 2>/dev/null; }
# an unreadable option (hyprctl / jq failure) restores as on, never as blank
key_was=$(opt key_press_enables_dpms);   [[ $key_was =~ ^[01]$ ]] || key_was=1
mouse_was=$(opt mouse_move_enables_dpms); [[ $mouse_was =~ ^[01]$ ]] || mouse_was=1

restore() {
    hyprctl --batch "keyword misc:key_press_enables_dpms $key_was ; keyword misc:mouse_move_enables_dpms $mouse_was" >/dev/null
}
trap restore EXIT
trap 'exit 1' INT TERM HUP

hyprctl --batch "keyword misc:key_press_enables_dpms 0 ; keyword misc:mouse_move_enables_dpms 0 ; dispatch dpms off" >/dev/null
sleep "$GRACE"
