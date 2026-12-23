#!/usr/bin/env bash
# Wraps hyprlock so the lock screen can run its own independent CRT shader
# (fx.lock_shader in controlpanel/themes/*.json), decoupled from whatever the
# desktop's own fx.screen_shader is doing -- either, both, or neither can be
# on. Pure hyprctl, no python3: an interpreter start (~200-300ms, imports +
# JSON reads) on *each side* of the lock is what made the shader visibly pop
# in late and turn off late -- confirmed by removing it: this script only
# does two IPC calls before hyprlock and one after, which is instant.
# themes.py (write_lock_shader, called from apply()/apply_fx_only() whenever
# a setting changes, never from here) is the only thing that ever writes
# crt-scanline-lock.frag; this script just swaps to it if present.
#
# Lock-side ordering (2026-09-28): the shader swap is instant, but hyprlock
# itself is not -- its own debug log shows "Resources gathered after ~160
# milliseconds" (screencopy + blur of the desktop) before its surface starts
# its fadeIn. Applying the shader *before* spawning hyprlock (the original
# approach) made the CRT snap on over the bare desktop for that ~160ms, then
# the lock card faded in on top of it a beat later -- a visible two-step
# rather than one transition. Spawning hyprlock first and delaying the
# shader swap lines the CRT up with the start of the card's fadeIn instead.
# LOCK_DELAY started at 0.16 (hyprlock's own measured resource-gather time)
# and was raised to 0.30 after real testing showed 0.16 still landed early --
# this is a tuned-by-eye value, not a hook into hyprlock's actual readiness.
# If hyprlock's startup cost changes on a future version, or the feel is off
# again, retune by eye rather than trusting the 160ms figure literally.
set -uo pipefail

# Locking pauses a running Pomodoro (2026-11-08): away from the screen is not focus time.
# Detached, so its Python start never delays the lock (see the timing note above).
setsid -f "$HOME/.config/taskbar/pomoctl" pause >/dev/null 2>&1

LOCK_SHADER="$HOME/.config/hypr/shaders/crt-scanline-lock.frag"
LOCK_DELAY="0.30"

# Snapshot whatever the desktop is actually showing right now (empty string
# if none) so it can be restored byte-for-byte on unlock -- no need to
# re-derive it from the theme config, and it's correct even mid-transition.
desktop_shader="$(hyprctl -j getoption decoration:screen_shader | jq -r '.str')"

if [ -f "$LOCK_SHADER" ]; then
    new_shader="$LOCK_SHADER"
else
    new_shader=""
fi

hyprlock &
lock_pid=$!

sleep "$LOCK_DELAY"
hyprctl keyword decoration:screen_shader "$new_shader" >/dev/null

wait "$lock_pid"

hyprctl keyword decoration:screen_shader "$desktop_shader" >/dev/null
