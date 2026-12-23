#!/usr/bin/env bash
# KEEP AWAKE — hold a systemd idle + sleep inhibitor, so hypridle neither locks nor
# turns the screens off, and the machine does not suspend on idle.
#   keep-awake.sh on [MIN] | off | toggle | status | until
#     on MIN   hold it for MIN minutes, then it ends by itself (no MIN: until turned off)
#     status   prints "on" / "off" (read by Waybar's qs-status.sh: keep it exactly that)
#     until    prints the epoch second a timed hold ends; nothing for an untimed one or off
#
# hypridle honours systemd inhibitors (`ignore_systemd_inhibit` is unset in
# hypridle.conf = false). The inhibitor is systemd-inhibit holding `sleep infinity`, or for a
# timed hold a loop that ends at the wall-clock time in keep-awake.until; its PID is in
# $XDG_RUNTIME_DIR, so logging out ends it.
# Closing the lid still suspends (logind's lid switch is not an idle action).
# Used by the Quick Settings tile (hypr/panels/qs.py).
set -uo pipefail
PIDF="${XDG_RUNTIME_DIR:-/tmp}/keep-awake.pid"
UNTILF="${XDG_RUNTIME_DIR:-/tmp}/keep-awake.until"

WHY="Quick Settings: Keep awake"

# Ours = the PID in the file is a systemd-inhibit carrying our --why. A timed hold ends by itself
# and leaves the file behind, so the PID could belong to another process by now: checking the
# command line (not only the name) keeps `off` from killing someone else's inhibitor.
running() {
  local p; p=$(cat "$PIDF" 2>/dev/null) || return 1
  [ -n "$p" ] || return 1
  [[ "$(ps -o args= -p "$p" 2>/dev/null)" == systemd-inhibit*"$WHY"* ]]
}

on() {
  local min="${1:-}" end=""
  if [[ -n "$min" ]]; then
    [[ "$min" =~ ^[0-9]+$ && "$min" -gt 0 ]] || { echo "keep-awake.sh: minutes must be a number > 0" >&2; exit 2; }
    end=$(( $(date +%s) + min * 60 ))
  elif running && [[ ! -f "$UNTILF" ]]; then
    return 0                            # already held until turned off
  fi
  off                                   # a new hold replaces the current one (e.g. a timed one)
  # a background job is not a process-group leader, so setsid execs in place: $! is the
  # inhibitor itself, leading its own session and process group (it outlives this script and
  # the panel; `off` ends the whole group)
  if [[ -n "$end" ]]; then
    # wall-clock end, checked every 20 s: `sleep N` counts only time awake, so after a suspend
    # it would hold past the end it promised
    setsid systemd-inhibit --what=idle:sleep --who="Keep awake" --why="$WHY" --mode=block \
        sh -c 'while [ "$(date +%s)" -lt "$1" ]; do sleep 20; done' keep-awake "$end" \
        </dev/null >/dev/null 2>&1 &
    echo "$end" > "$UNTILF"
  else
    setsid systemd-inhibit --what=idle:sleep --who="Keep awake" --why="$WHY" --mode=block \
        sleep infinity </dev/null >/dev/null 2>&1 &
    rm -f -- "$UNTILF"
  fi
  echo $! > "$PIDF"
  disown 2>/dev/null || true
}

off() {
  if running; then
    p=$(cat "$PIDF")
    # the whole group: the inhibitor and what it holds (sleep, or the timed loop and its sleep)
    kill -- "-$p" 2>/dev/null || kill "$p" 2>/dev/null || true
  fi
  rm -f -- "$PIDF" "$UNTILF"
}

case "${1:-status}" in
  on) on "${2:-}" ;;
  off) off ;;
  toggle) if running; then off; else on; fi ;;
  status) running && echo on || echo off ;;
  until) running && [[ -f "$UNTILF" ]] && cat "$UNTILF" ;;
  *) echo "usage: keep-awake.sh on [MIN]|off|toggle|status|until" >&2; exit 2 ;;
esac
exit 0
