#!/usr/bin/env bash
# Bounded, daemon-timed "screen + windows" glitch pulse
# (fx.distortion.screen_desktop / screen_lock, independent of each other).
#
# Root cause fixed here (docs/troubleshooting/cyberpunk-shader-freeze.md):
# debug:damage_tracking used to be pinned to 0 by static hyprland.conf for as
# long as the pulse was merely *enabled*, not just during each ~duration_ms
# flash -- a continuous full-frame-redraw GPU cost that hard-froze this
# machine's hybrid Intel+NVIDIA GPU once already. This script is now the
# ONLY thing that ever sets damage_tracking to 0, and only for the real
# flash window, then straight back to 2.
#
# It's also the sole TIMER for the pulse (controlpanel/themes.py's
# render_crt_shader docstring has the full reasoning): the flash shader files
# (crt-scanline{,-lock}-pulse.frag) bake the distortion in at constant full
# strength with no internal time-based gating, so there's no second clock to
# drift out of phase with this one.
#
# Snapshot/restore of decoration:screen_shader is the same technique
# hypr/scripts/lock-with-shader.sh already uses for its own swap -- whatever
# is actually live gets restored byte-for-byte, no need to guess the
# "resting" value. Both scripts write that same global hyprctl keyword
# independently; a pulse landing in the exact moment of a lock/unlock
# transition is a rare, self-correcting (next cycle) cosmetic race, not a
# safety issue -- not worth coordinating further for a cosmetic effect.
#
# Pure hyprctl/jq, no python3: this loop re-reads state every cycle, so an
# interpreter start on each read would be wasted, recurring cost.
set -uo pipefail

STATE="$HOME/.local/state/screen-glitch/state.json"
DESKTOP_PULSE="$HOME/.config/hypr/shaders/crt-scanline-pulse.frag"
LOCK_PULSE="$HOME/.config/hypr/shaders/crt-scanline-lock-pulse.frag"

while true; do
    if [ ! -f "$STATE" ]; then
        sleep 5
        continue
    fi

    desktop_enabled="$(jq -r '.desktop_enabled' "$STATE" 2>/dev/null)"
    lock_enabled="$(jq -r '.lock_enabled' "$STATE" 2>/dev/null)"
    if [ "$desktop_enabled" != "true" ] && [ "$lock_enabled" != "true" ]; then
        sleep 5
        continue
    fi

    interval="$(jq -r '.interval_seconds' "$STATE")"
    sleep "$interval"

    # Re-check after sleeping -- a setting change mid-wait should skip a
    # stale pulse, not fire with old timing/enabled state.
    desktop_enabled="$(jq -r '.desktop_enabled' "$STATE" 2>/dev/null)"
    lock_enabled="$(jq -r '.lock_enabled' "$STATE" 2>/dev/null)"

    if pidof hyprlock >/dev/null; then
        [ "$lock_enabled" = "true" ] || continue
        pulse_shader="$LOCK_PULSE"
    else
        [ "$desktop_enabled" = "true" ] || continue
        pulse_shader="$DESKTOP_PULSE"
    fi
    [ -f "$pulse_shader" ] || continue

    duration_ms="$(jq -r '.duration_ms' "$STATE")"
    current="$(hyprctl -j getoption decoration:screen_shader | jq -r '.str')"

    hyprctl keyword decoration:screen_shader "$pulse_shader" >/dev/null
    hyprctl keyword debug:damage_tracking 0 >/dev/null
    sleep "$(awk -v ms="$duration_ms" 'BEGIN { print ms / 1000 }')"
    hyprctl keyword debug:damage_tracking 2 >/dev/null
    hyprctl keyword decoration:screen_shader "$current" >/dev/null
done
