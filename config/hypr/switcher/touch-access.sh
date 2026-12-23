#!/usr/bin/env bash
# touch-access.sh -- let your logged-in session READ the built-in touchpad, for the Alt+Tab
# switcher's 3-finger slide (hypr-switcher follows your fingers live). Run once, as root:
#
#     sudo bash ~/.config/hypr/switcher/touch-access.sh           # install
#     sudo bash ~/.config/hypr/switcher/touch-access.sh --remove  # undo
#
# What it does: one udev rule tags only the ELAN touchpad with `uaccess`. systemd-logind then
# gives the user of the active seat session (you, on tty1) a read/write ACL on that one device
# node, and takes it away at logout. No group membership, and no other input device (the
# keyboard stays unreadable to your programs). The `input` group would open every device.
set -euo pipefail

RULE=/etc/udev/rules.d/72-touchpad-switcher.rules   # < 73: uaccess is applied by 73-seat-late
NAME='ELAN0504:01 04F3:3091 Touchpad'

[[ $EUID -eq 0 ]] || { echo "run it with sudo: sudo bash $0 ${1:-}" >&2; exit 1; }

if [[ "${1:-}" == --remove ]]; then
    rm -f -- "$RULE"
    echo "removed $RULE"
else
    cat > "$RULE" <<EOF
# Read access to the built-in touchpad for the user of the active seat session (uaccess ACL),
# for the Alt+Tab switcher's 3-finger slide: ~/.config/hypr/switcher (hypr-switcher).
# Installed by ~/.config/hypr/switcher/touch-access.sh; remove with its --remove.
SUBSYSTEM=="input", KERNEL=="event*", ENV{ID_INPUT_TOUCHPAD}=="1", ATTRS{name}=="$NAME", TAG+="uaccess"
EOF
    echo "wrote $RULE"
fi

udevadm control --reload-rules

# Re-run the rules on the touchpad's event node itself. (Not `trigger --attr-match=name=...`:
# eventN has no `name` attribute -- it lives on the parent inputN -- so that matched nothing
# and the rule never applied: the first version of this script, 2026-12-15.)
found=0
for dev in /sys/class/input/event*; do
    if [[ "$(cat "$dev/device/name" 2>/dev/null)" == "$NAME" ]]; then
        found=1
        udevadm trigger --action=change "$dev"
        udevadm settle
        node=/dev/input/$(basename "$dev")
        echo "$node ACL:"; getfacl -p "$node" 2>/dev/null | grep '^user' || true
    fi
done
[[ $found -eq 1 ]] || echo "warning: no input device named '$NAME' found" >&2
echo "done. The switcher notices within ~20 s; no restart needed."
