#!/usr/bin/env python3
"""Bluetooth control panel.

UI chain:  Waybar #bluetooth (left-click)  ->  panels/launch bt  ->  bt.py  ->  bluetoothctl  ->  BlueZ

Owns no state. Every action is a plain bluetoothctl call. First-time pairing of
a new device with a PIN is handed off to blueman-manager (Advanced).
"""

import os
import re
import sys

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _panel import (  # noqa: E402
    Panel, run, out, run_async, after, spawn, label, hbox, vbox, icon_button, clickable_row,
)

ICONS = {
    "audio-card": "󰓃", "audio-headset": "󰋋", "audio-headphones": "󰋋",
    "input-keyboard": "󰌌", "input-mouse": "󰦋", "input-gaming": "󰊗",
    "phone": "󰄡", "computer": "󰟀",
}


def dev_glyph(icon):
    return ICONS.get(icon, "󰂱")


class BtPanel(Panel):
    app_id = "dev.hypr.panel.bt"
    title = "Bluetooth"

    def __init__(self):
        super().__init__()
        self._switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        self._switch_h = self._switch.connect("state-set", self._on_toggle_power)

    def header_extra(self):
        return self._switch

    # -- data (worker thread) ------------------------------------------
    def load_data(self):
        d = {"powered": "Powered: yes" in out(["bluetoothctl", "show"])}
        if not d["powered"]:
            return d
        d["devices"] = self._devices()
        return d

    def _info(self, mac):
        txt = out(["bluetoothctl", "info", mac])
        d = {"mac": mac, "name": mac, "connected": False, "paired": False,
             "icon": "", "battery": None}
        for ln in txt.splitlines():
            ln = ln.strip()
            if ln.startswith("Name:"):
                d["name"] = ln.split(": ", 1)[1]
            elif ln.startswith("Connected:"):
                d["connected"] = ln.endswith("yes")
            elif ln.startswith("Paired:"):
                d["paired"] = ln.endswith("yes")
            elif ln.startswith("Icon:"):
                d["icon"] = ln.split(": ", 1)[1]
            elif ln.startswith("Battery Percentage:"):
                m = re.search(r"\((\d+)\)", ln)
                if m:
                    d["battery"] = int(m.group(1))
        return d

    def _devices(self):
        macs = []
        for ln in out(["bluetoothctl", "devices"]).splitlines():
            p = ln.split(" ", 2)
            if len(p) >= 2 and p[0] == "Device":
                macs.append(p[1])
        devs = [self._info(m) for m in macs]
        devs.sort(key=lambda x: (not x["connected"], not x["paired"], x["name"].lower()))
        return devs

    # -- render (main loop) ------------------------------------------
    def render(self, d):
        on = d["powered"]
        self._switch.handler_block(self._switch_h)
        self._switch.set_active(on)
        self._switch.handler_unblock(self._switch_h)

        if not on:
            self.body.append(label("Bluetooth is off", "subtle"))
            self._footer()
            return

        act = hbox(6)
        self._spinner = Gtk.Spinner()
        act.append(self._spinner)
        act.append(icon_button("  Scan", "Discover nearby devices", css="pill",
                               on_click=self._scan))
        act.append(Gtk.Box(hexpand=True))
        self.body.append(act)

        devs = d["devices"]
        conn = [x for x in devs if x["connected"]]
        other = [x for x in devs if not x["connected"]]

        if conn:
            self.body.append(label("Connected", "subtle"))
            box = vbox(2, "list")
            for x in conn:
                box.append(self._row(x, connected=True))
            self.body.append(box)

        self.body.append(label("Devices", "subtle"))
        box = vbox(2, "list")
        if other:
            for x in other:
                box.append(self._row(x, connected=False))
        else:
            box.append(label("no devices — press Scan", "meta"))
        sc = Gtk.ScrolledWindow(propagate_natural_height=True, max_content_height=230)
        sc.add_css_class("list-scroll")
        sc.set_child(box)
        self.body.append(sc)

        self._footer()

    def _row(self, x, connected):
        r = hbox(8)
        r.append(label(dev_glyph(x["icon"])))
        nm = label(x["name"])
        nm.set_hexpand(True)
        r.append(nm)
        if x["battery"] is not None:
            r.append(label(f"{x['battery']}%", "meta"))
        if connected:
            r.append(icon_button("Disconnect", css="pill danger",
                                 on_click=lambda m=x["mac"]: self._act(["bluetoothctl", "disconnect", m])))
            wrap = Gtk.Box()
            wrap.add_css_class("row")
            r.set_hexpand(True)
            wrap.append(r)
            return wrap
        if x["paired"]:
            r.append(icon_button("✕", "Remove this device", css="pill",
                                 on_click=lambda m=x["mac"]: self._act(["bluetoothctl", "remove", m])))
        return clickable_row(r, lambda m=x["mac"]: self._connect(m))

    def _footer(self):
        self.body.append(Gtk.Separator())
        f = hbox(6)
        f.append(Gtk.Box(hexpand=True))
        f.append(icon_button("Advanced…", "blueman-manager", css="pill",
                             on_click=self._advanced))
        self.body.append(f)

    # -- actions ------------------------------------------
    def _on_toggle_power(self, _sw, state):
        run_async(["bluetoothctl", "power", "on" if state else "off"], self._after)
        return True

    def _scan(self):
        self._busy(True)
        run_async(["bluetoothctl", "--timeout", "12", "scan", "on"],
                  lambda _r: self.refresh(), timeout=20)

    def _connect(self, mac):
        # Trust first: an untrusted device makes BlueZ ask Blueman to authorize
        # every profile connection ("Authorization request for: … Handsfree Audio
        # Gateway"), and the link drops if that isn't answered. Harmless if already trusted.
        self._busy(True)
        run_async(["bluetoothctl", "trust", mac],
                  lambda _r: run_async(["bluetoothctl", "connect", mac], self._after, timeout=25))

    def _act(self, argv):
        self._busy(True)
        run_async(argv, self._after)

    def _advanced(self):
        spawn(["blueman-manager"])
        self.dismiss()

    def _busy(self, on):
        sp = getattr(self, "_spinner", None)
        if sp:
            sp.start() if on else sp.stop()

    def _after(self, _res):
        self._busy(False)
        after(400, self.refresh)


if __name__ == "__main__":
    BtPanel().run(None)
