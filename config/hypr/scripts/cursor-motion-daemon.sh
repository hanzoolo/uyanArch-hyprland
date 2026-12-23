#!/usr/bin/env bash
# Cursor motion effects: breathing size + slow colour rotation
# (Settings > Input > Cursor). Same shape as this project's other
# fx daemons -- polls its own tiny state file
# (controlpanel/backends.py:JsonKey, written by the Settings app) instead of
# computing anything at trigger time.
#
# Deliberately does NOT touch decoration:screen_shader or debug:damage_tracking
# -- this only ever calls `hyprctl setcursor`, the same safe mechanism
# already proven this session (the retired cursor-glitch daemon used it too,
# and this is the same command tested clean before it shipped). Each call
# reloads the XCursor theme from disk, so the tick is 1 s at rest and only
# speeds up while breathing is on: period/16 (>= 0.25 s), i.e. ~16 samples per
# breath. A fixed 1 s tick aliased short periods (1 s looked frozen, 2 s
# flickered); Settings now limits the period to >= 4 s, so at most 4 calls/s.
#
# At rest (both effects off) this just makes sure the cursor matches
# $cursorTheme/$cursorSize once at startup, then leaves it alone -- it never
# fights the plain Settings > Cursor theme/size controls.
set -uo pipefail

STATE="${CURSOR_MOTION_STATE:-$HOME/.local/state/cursor-motion/state.json}"
VARS="$HOME/.config/hypr/variables.conf"
HYPRCONF="$HOME/.config/hypr/hyprland.conf"
CMD="${CURSOR_MOTION_CMD:-hyprctl setcursor}"   # override for testing only

# every installed Moga-Neon theme that actually ships cursors (read once)
mapfile -t COLORS < <(ls -d /usr/share/icons/Moga-Neon-*/cursors \
    "$HOME"/.local/share/icons/Moga-Neon-*/cursors 2>/dev/null \
    | sed 's#.*/Moga-Neon-\([^/]*\)/cursors#\1#' | sort -u)
[ "${#COLORS[@]}" -gt 0 ] || COLORS=(Cyan)

last_theme=""
last_size=""
last_mtime=""

while true; do
    # a `hyprctl reload` (Settings saving an input/zoom option) can reset the
    # cursor; re-apply ours whenever the config files change
    mtime="$(stat -c %Y "$HYPRCONF" "$VARS" 2>/dev/null | tr '\n' ' ')"
    if [ "$mtime" != "$last_mtime" ]; then
        last_mtime="$mtime"
        last_theme=""
    fi

    base_theme="$(sed -n 's/^\$cursorTheme *= *//p' "$VARS" | head -1)"
    base_size="$(sed -n 's/^\$cursorSize *= *//p' "$VARS" | head -1)"
    base_theme="${base_theme:-Adwaita}"
    base_size="${base_size:-24}"

    pulse_enabled="false"
    rotate_enabled="false"
    pulse_period="4"
    rotate_interval="20"
    if [ -f "$STATE" ]; then
        pulse_enabled="$(jq -r '.pulse_enabled // false' "$STATE" 2>/dev/null)"
        rotate_enabled="$(jq -r '.rotate_enabled // false' "$STATE" 2>/dev/null)"
        pulse_period="$(jq -r '.pulse_period_seconds // 4' "$STATE" 2>/dev/null)"
        rotate_interval="$(jq -r '.rotate_interval_seconds // 20' "$STATE" 2>/dev/null)"
    fi

    now="$(date +%s.%N)"

    if [ "$rotate_enabled" = "true" ]; then
        idx=$(awk -v now="$now" -v n="${#COLORS[@]}" -v interval="$rotate_interval" \
            'BEGIN { i = int(now / interval) % n; print i }')
        theme="Moga-Neon-${COLORS[$idx]}"
    else
        theme="$base_theme"
    fi

    if [ "$pulse_enabled" = "true" ]; then
        size=$(awk -v now="$now" -v base="$base_size" -v period="$pulse_period" \
            'BEGIN {
                phase = (now / period) - int(now / period);
                tri = (phase < 0.5) ? phase * 2 : (1 - phase) * 2;
                printf "%d", base + tri * 8;
            }')
    else
        size="$base_size"
    fi

    if [ "$theme" != "$last_theme" ] || [ "$size" != "$last_size" ]; then
        $CMD "$theme" "$size" >/dev/null
        last_theme="$theme"
        last_size="$size"
    fi

    if [ "$pulse_enabled" = "true" ]; then
        sleep "$(awk -v p="$pulse_period" 'BEGIN { s = p / 16; if (s < 0.25) s = 0.25; print s }')"
    else
        sleep 1
    fi
done
