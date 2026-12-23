#!/usr/bin/env bash
# Wi-Fi quick menu.
#
# UI chain:  Waybar #network (left-click)  ->  wifi-menu.sh  ->  nmcli  ->  NetworkManager
#
# This script owns no state. Every action is a plain nmcli call; NetworkManager
# stays the single connection manager. Right-click on the Waybar module opens
# nm-connection-editor for advanced configuration.

set -euo pipefail

menu() { rofi -dmenu -i -p "Wi-Fi" "$@"; }
notify() { command -v notify-send >/dev/null && notify-send -a "Wi-Fi" "$1" "${2:-}" || true; }
wifi_dev() { nmcli -t -f DEVICE,TYPE dev status | awk -F: '$2=="wifi"{print $1; exit}'; }

# --- radio off: only offer to turn it on ---------------------------------------
if [ "$(nmcli -t radio wifi)" != "enabled" ]; then
    sel=$(printf '%s\n' "󰖩  Enable Wi-Fi" "  Connection editor…" | menu -format i) || exit 0
    case "$sel" in
        0) nmcli radio wifi on && notify "Radio enabled" ;;
        1) setsid -f nm-connection-editor >/dev/null 2>&1 ;;
    esac
    exit 0
fi

active=$(nmcli -t -f ACTIVE,SSID dev wifi | awk -F: '$1=="yes"{print $2; exit}')

# --- scan results: dedupe by SSID, strongest signal wins ----------------------
mapfile -t rows < <(
    nmcli -t -f SSID,SIGNAL,SECURITY dev wifi | sed 's/\\:/\x1f/g' | awk -F: '
        $1 != "" {
            s=$1; gsub(/\x1f/,":",s)
            if (!(s in sig) || $2+0 > sig[s]) { sig[s]=$2+0; sec[s]=$3 }
        }
        END { for (s in sig) printf "%d\t%s\t%s\n", sig[s], s, sec[s] }
    ' | sort -rn
)

entries=() ; kinds=()          # parallel arrays; rofi returns the index
for r in "${rows[@]}"; do
    IFS=$'\t' read -r sig ssid sec <<< "$r"
    mark=" " ; [ "$ssid" = "$active" ] && mark=""
    lock="" ; [ -n "$sec" ] && [ "$sec" != "--" ] && lock=" 󰌾"
    entries+=( "$(printf '%s  %s  (%s%%)%s' "$mark" "$ssid" "$sig" "$lock")" )
    kinds+=( "net:$ssid" )
done
entries+=( "󰑓  Rescan" )               ; kinds+=( "rescan" )
entries+=( "󰖪  Disconnect" )            ; kinds+=( "disconnect" )
entries+=( "󰖭  Disable Wi-Fi" )         ; kinds+=( "radio-off" )
entries+=( "  Connection editor…" )   ; kinds+=( "editor" )

sel=$(printf '%s\n' "${entries[@]}" | menu -format i) || exit 0
[ -z "$sel" ] && exit 0
kind=${kinds[$sel]}

case "$kind" in
    rescan)     nmcli dev wifi rescan >/dev/null 2>&1 || true; exec "$0" ;;
    disconnect) nmcli dev disconnect "$(wifi_dev)" && notify "Disconnected" ;;
    radio-off)  nmcli radio wifi off && notify "Radio disabled" ;;
    editor)     setsid -f nm-connection-editor >/dev/null 2>&1 ;;
    net:*)
        ssid=${kind#net:}
        if nmcli -t -f NAME connection show | grep -qxF "$ssid"; then
            nmcli connection up id "$ssid" && notify "Connected" "$ssid" || notify "Failed" "$ssid"
        else
            row=$(printf '%s\n' "${rows[@]}" | awk -F'\t' -v s="$ssid" '$2==s{print;exit}')
            secure=$(cut -f3 <<< "$row")
            if [ -n "$secure" ] && [ "$secure" != "--" ]; then
                pw=$(rofi -dmenu -password -p "Password for $ssid" </dev/null) || exit 0
                nmcli dev wifi connect "$ssid" password "$pw" && notify "Connected" "$ssid" || notify "Failed" "$ssid"
            else
                nmcli dev wifi connect "$ssid" && notify "Connected" "$ssid" || notify "Failed" "$ssid"
            fi
        fi
        ;;
esac
