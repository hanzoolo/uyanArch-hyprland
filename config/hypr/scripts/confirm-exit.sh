#!/bin/bash
# Confirmation dialog for SUPER+SHIFT+Backspace (exit Hyprland / log out).
# zenity defaults focus to "Yes", so pressing Enter without reading confirms the exit.

zenity --question \
    --title="Exit Hyprland?" \
    --text="⚠️  This will log you out of Hyprland immediately.\n\nAll unsaved work in open apps may be lost.\n\n<b>Pressing Enter presses \"Yes\" — be sure before you press it.</b>" \
    --width=350 || exit 0

# hyprshutdown closes every app gracefully, then makes Hyprland exit by itself, and
# uwsm ends the session behind it. That is the "Hyprland leaves on its own" path.
# Do NOT add `--no-exit && uwsm stop`: that has uwsm SIGTERM the compositor, and
# Hyprland then segfaults in libaquamarine on teardown (second screen glitches, slow
# shutdown -- 5 of 5 boots up to 2026-09-26). Do NOT use `hyprctl dispatch exit`
# either: it skips the graceful app close (and `man uwsm` says not to).
# Hyprland's exec swallows stderr, so a missing binary must say so out loud.
if ! command -v hyprshutdown >/dev/null; then
    notify-send -u critical "Cannot log out" "hyprshutdown is not installed (sudo pacman -S hyprshutdown)"
    exit 1
fi
hyprshutdown --no-fork || notify-send -u critical "Log out failed" "hyprshutdown exited with an error"
