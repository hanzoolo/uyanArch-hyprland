#!/usr/bin/env bash
# Bluetooth quick menu.
#
# UI chain:  Waybar #bluetooth (left-click)  ->  bt-menu.sh  ->  bluetoothctl  ->  BlueZ
#
# Owns no state. Every action is a plain bluetoothctl call; BlueZ + bluetooth.service
# stay in charge. Right-click on the Waybar module opens blueman-manager for
# pairing wizards and advanced options.

set -euo pipefail

menu() { rofi -dmenu -i -p "Bluetooth" "$@"; }
notify() { command -v notify-send >/dev/null && notify-send -a "Bluetooth" "$1" "${2:-}" || true; }

powered=$(bluetoothctl show | awk '/Powered:/{print $2; exit}')

# --- powered off: only offer to turn it on ------------------------------------
if [ "$powered" != "yes" ]; then
    sel=$(printf '%s\n' "  Enable Bluetooth" "  Blueman…" | menu -format i) || exit 0
    case "$sel" in
        0) bluetoothctl power on >/dev/null && notify "Powered on" ;;
        1) setsid -f blueman-manager >/dev/null 2>&1 ;;
    esac
    exit 0
fi

# --- known devices (paired + already-discovered) ------------------------------
mapfile -t connected < <(bluetoothctl devices Connected | awk '{print $2}')
is_connected() { printf '%s\n' "${connected[@]}" | grep -qxF "$1"; }

entries=() ; kinds=()
while read -r _ mac name; do
    [ -z "$mac" ] && continue
    if is_connected "$mac"; then icon="" ; else icon="" ; fi
    entries+=( "$(printf '%s  %s' "$icon" "$name")" ) ; kinds+=( "dev:$mac" )
done < <(bluetoothctl devices)

entries+=( "󰂲  Scan for devices" )  ; kinds+=( "scan" )
entries+=( "󰂲  Disable Bluetooth" ) ; kinds+=( "power-off" )
entries+=( "  Blueman…" )          ; kinds+=( "blueman" )

sel=$(printf '%s\n' "${entries[@]}" | menu -format i) || exit 0
[ -z "$sel" ] && exit 0
kind=${kinds[$sel]}

case "$kind" in
    scan)
        notify "Scanning…" "10 seconds"
        bluetoothctl --timeout 10 scan on >/dev/null 2>&1 || true
        exec "$0"
        ;;
    power-off) bluetoothctl power off >/dev/null && notify "Powered off" ;;
    blueman)   setsid -f blueman-manager >/dev/null 2>&1 ;;
    dev:*)
        mac=${kind#dev:}
        name=$(bluetoothctl info "$mac" | awk -F': ' '/Name:/{print $2; exit}')
        if is_connected "$mac"; then
            bluetoothctl disconnect "$mac" >/dev/null && notify "Disconnected" "$name"
        else
            # pair+trust on first use; harmless if already done
            bluetoothctl info "$mac" | grep -q 'Paired: yes' || bluetoothctl pair "$mac" >/dev/null 2>&1 || true
            bluetoothctl trust "$mac" >/dev/null 2>&1 || true
            if bluetoothctl connect "$mac" >/dev/null 2>&1; then
                notify "Connected" "$name"
            else
                notify "Failed to connect" "$name"
            fi
        fi
        ;;
esac
