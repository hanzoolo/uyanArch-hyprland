#!/usr/bin/env python3
"""Wi-Fi control panel.

UI chain:  Waybar #network (left-click)  ->  panels/launch wifi  ->  wifi.py  ->  nmcli  ->  NetworkManager

Owns no state. Every action is a plain nmcli call. Right-click on the Waybar
module still opens nm-connection-editor.

Layout contract
---------------
The card is two fixed parts and one variable one:

    header   title + the radio Toggle      always, built once, never re-rendered
    status   dot + what Wi-Fi is doing     always, every state
    body     actions / networks / hotspot  varies with the state

The Toggle lives in the header (see _panel.Toggle), so no system state can
remove the only control that turns Wi-Fi back on. Everything that needs the
radio is *disabled*, not deleted, when the radio is off -- the panel keeps the
same shape and the same affordances whether Wi-Fi is on or off.

States handled: no adapter / hardware-blocked / off / unavailable / unmanaged /
disconnected / connecting / connected.
"""

import os
import re
import shutil
import sys

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qr  # noqa: E402
from _panel import (  # noqa: E402
    Panel, Toggle, out, run_async, after, spawn, parallel,
    label, hbox, vbox, icon_button, clickable_row, section,
)

HOTSPOT_CON = "Hotspot"
SIGNAL_GLYPHS = ["󰤯", "󰤟", "󰤢", "󰤥", "󰤨"]

# every state the panel can be in, with the dot colour and the words for it.
# "radio" says whether the Wi-Fi radio is up, i.e. whether scanning and the
# network list mean anything; the Toggle is shown in all of them.
STATES = {
    "no-adapter":  ("off",  "No Wi-Fi adapter",  False),
    "hw-blocked":  ("bad",  "Blocked by hardware switch", False),
    "off":         ("off",  "Wi-Fi is off",      False),
    "unavailable": ("bad",  "Adapter unavailable", False),
    "unmanaged":   ("bad",  "Not managed by NetworkManager", False),
    "connecting":  ("busy", "Connecting…",       True),
    "connected":   ("ok",   "Connected",         True),
    "disconnected": ("off", "Not connected",     True),
}


def sig_glyph(pct):
    return SIGNAL_GLYPHS[min(4, max(0, int(pct) // 25))]


def nm_split(line):
    fields = re.split(r"(?<!\\):", line)
    return [f.replace("\\:", ":").replace("\\\\", "\\") for f in fields]


def wifi_dev(status_out):
    """(device, raw nmcli state) for the first wifi device, ("", "") if none."""
    for ln in status_out.splitlines():
        f = nm_split(ln)
        if len(f) >= 3 and f[1] == "wifi":
            return f[0], f[2]
    return "", ""


def classify(hw_ok, radio_on, dev, dev_state):
    """The single place that decides which state the panel is in."""
    if not dev:
        return "no-adapter"
    if not hw_ok:
        return "hw-blocked"
    if not radio_on:
        return "off"
    if dev_state.startswith("connecting") or dev_state.startswith("deactivating"):
        return "connecting"
    if dev_state.startswith("connected"):
        return "connected"
    if dev_state.startswith("unmanaged"):
        return "unmanaged"
    if dev_state.startswith("unavailable"):
        return "unavailable"
    return "disconnected"


class WifiPanel(Panel):
    app_id = "dev.hypr.panel.wifi"
    title = "Wi-Fi"
    poll_ms = 2000           # pick up changes made outside the panel

    def __init__(self):
        super().__init__()
        self._toggle = Toggle(self._request_radio)
        self._busy_n = 0
        self._did_autoscan = False
        self._note = ""      # one-line result of the last failed action

    def header_extra(self):
        return self._toggle.widget

    # -- data (worker thread) ------------------------------------------
    def probe(self):
        """Two terse calls -- cheap enough to run every couple of seconds."""
        radio = out(["nmcli", "-t", "-f", "WIFI-HW,WIFI", "radio"])
        dev, st = wifi_dev(out(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE",
                                "dev", "status"]))
        return f"{radio}|{dev}|{st}"

    def load_data(self):
        j = parallel({
            "status": ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "dev", "status"],
            "radio": ["nmcli", "-t", "-f", "WIFI-HW,WIFI", "radio"],
            "list": ["nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL,SECURITY",
                     "dev", "wifi", "list", "--rescan", "no"],
            "cons": ["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"],
            "active_cons": ["nmcli", "-t", "-f", "NAME", "connection", "show", "--active"],
            "ipshow": ["nmcli", "-t", "-f", "GENERAL.DEVICE,GENERAL.TYPE,IP4.ADDRESS",
                       "dev", "show"],
        })

        dev, dev_state = wifi_dev(j["status"])
        hw, _, sw = j["radio"].partition(":")
        hw_ok, radio_on = hw != "disabled", sw == "enabled"
        self.dev = dev

        d = {
            "dev": dev,
            "dev_state": dev_state,
            "radio_on": radio_on,
            "hw_ok": hw_ok,
            "state": classify(hw_ok, radio_on, dev, dev_state),
            "_probe": f"{j['radio']}|{dev}|{dev_state}",
        }
        if not STATES[d["state"]][2]:
            return d                     # radio down: nothing below is meaningful

        active, sig, rows = None, "", {}
        for ln in j["list"].splitlines():
            f = nm_split(ln)
            if len(f) < 4 or not f[1]:
                continue
            is_active, ssid, s, sec = f[0] == "yes", f[1], int(f[2] or 0), f[3]
            if is_active:
                active, sig = ssid, f[2]
            if ssid not in rows or s > rows[ssid][0]:
                rows[ssid] = (s, sec)
        d["active"], d["signal"] = active, sig
        d["scan"] = sorted(([s, v[0], v[1]] for s, v in rows.items()), key=lambda r: -r[1])

        d["ip"] = self._wifi_ip(j["ipshow"], dev)
        d["saved"] = {nm_split(ln)[0] for ln in j["cons"].splitlines()
                      if len(nm_split(ln)) >= 2 and nm_split(ln)[1] == "802-11-wireless"}
        d["dnsmasq"] = bool(shutil.which("dnsmasq"))
        d["hotspot_active"] = HOTSPOT_CON in j["active_cons"].splitlines()
        d["hs_ssid"] = "arch-hotspot"
        if HOTSPOT_CON in d["saved"]:
            d["hs_ssid"] = self._field(["802-11-wireless.ssid"], HOTSPOT_CON) or d["hs_ssid"]
            if d["hotspot_active"]:
                d["hs_psk"] = self._field(
                    ["802-11-wireless-security.psk"], HOTSPOT_CON, secret=True)
        return d

    @staticmethod
    def _wifi_ip(ipshow, dev):
        cur, is_wifi = None, False
        for ln in ipshow.splitlines():
            if ln.startswith("GENERAL.DEVICE:"):
                cur = ln.split(":", 1)[1]
                is_wifi = False
            elif ln.startswith("GENERAL.TYPE:"):
                is_wifi = ln.split(":", 1)[1] == "wifi"
            elif ln.startswith("IP4.ADDRESS") and is_wifi and (not dev or cur == dev):
                return ln.split(":", 1)[1]
        return ""

    def _field(self, fields, con, secret=False):
        argv = ["nmcli"] + (["-s"] if secret else []) + ["-t", "-f", ",".join(fields),
                                                          "connection", "show", con]
        line = out(argv).split(":", 1)
        return line[1] if len(line) == 2 else ""

    # -- render (main loop) ------------------------------------------
    def can_refresh(self):
        """Never re-render out from under an open password/hotspot form."""
        form = getattr(self, "_form", None)
        return self._busy_n == 0 and not (form is not None and form.get_reveal_child())

    def render(self, d):
        state = d["state"]
        dot, words, radio_live = STATES[state]
        self.dev = d.get("dev", "")

        # The switch mirrors the *radio*, not the link: "connected" and
        # "disconnected" are both Wi-Fi-on. It is only insensitive when there
        # is genuinely nothing to switch (no adapter, hardware kill switch).
        can_switch = state not in ("no-adapter", "hw-blocked")
        self._toggle.sync(d["radio_on"], sensitive=can_switch,
                          tooltip=words if not can_switch else
                          ("Wi-Fi on" if d["radio_on"] else "Wi-Fi off"))

        self.body.append(self._status_row(d, dot, words))
        self.body.append(self._actions_row(d, radio_live))

        if not radio_live:
            self.body.append(label(
                "Scanning and networks are unavailable while Wi-Fi is off."
                if state == "off" else words, "hint-dim"))
            self._note_row()
            self._footer()
            return

        self.body.append(section("NETWORKS"))
        self.body.append(self._network_list(d))

        self._form = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.body.append(self._form)

        self._hotspot_section(d)
        self._note_row()
        self._footer()

        # first open: show the cached list instantly, then refresh it with a
        # real scan in the background (the cache is often stale/sparse).
        if not self._did_autoscan:
            self._did_autoscan = True
            self._rescan()

    def _status_row(self, d, dot, words):
        """One line, present in every state: dot + what is going on + signal."""
        box = vbox(1)
        top = hbox(7, "status")
        top.append(label("", f"state-dot {dot}"))
        name = label(d.get("active") or words)
        name.set_hexpand(True)
        name.add_css_class("status-name")
        top.append(name)
        if d.get("active") and d.get("signal"):
            top.append(label(f"{sig_glyph(d['signal'])} {d['signal']}%", "meta"))
        box.append(top)
        if d.get("active"):
            box.append(label(d.get("ip") or "no address", "meta indent"))
        return box

    def _actions_row(self, d, radio_live):
        """Always present. Buttons that need the radio go insensitive, not away,
        so the panel keeps its shape across an off -> on transition."""
        row = hbox(6, "actions")
        if d.get("active"):
            row.append(icon_button("Disconnect", "Drop this network", css="pill danger",
                                   on_click=self._disconnect))
            row.append(icon_button("  QR", "Show QR for this network", css="pill",
                                   on_click=self._show_qr))
        row.append(Gtk.Box(hexpand=True))
        self._spinner = Gtk.Spinner()
        row.append(self._spinner)
        rescan = icon_button("  Rescan", "Scan for networks", css="pill",
                             on_click=self._rescan)
        rescan.set_sensitive(radio_live)
        row.append(rescan)
        if self._busy_n:
            self._spinner.start()
        return row

    def _network_list(self, d):
        ssid, saved = d.get("active"), d["saved"]
        lst = vbox(1, "list")
        n = 0
        for s, g, sec in d["scan"]:
            if s == ssid:
                continue
            n += 1
            r = hbox(8)
            r.append(label(sig_glyph(g), "sig"))
            nm = label(s)
            nm.set_hexpand(True)
            r.append(nm)
            if s in saved:
                r.append(label("saved", "tag"))
            if sec and sec != "--":
                r.append(label("󰌾", "meta"))
            lst.append(clickable_row(
                r, lambda s=s, sec=sec: self._connect(s, sec, s in saved)))
        if not n:
            lst.append(label("  no networks found — press Rescan", "meta"))
            return lst
        sc = Gtk.ScrolledWindow(propagate_natural_height=True, max_content_height=210)
        sc.add_css_class("list-scroll")
        sc.set_child(lst)
        return sc

    def _note_row(self):
        if self._note:
            self.body.append(label(self._note, "error"))

    def _footer(self):
        self.body.append(Gtk.Separator())
        f = hbox(6)
        f.append(Gtk.Box(hexpand=True))
        f.append(icon_button("Advanced…", "nm-connection-editor", css="pill quiet",
                             on_click=self._advanced))
        self.body.append(f)

    def _hotspot_section(self, d):
        head = hbox(6)
        head.append(section("HOTSPOT"))
        head.append(Gtk.Box(hexpand=True))
        head.append(label("on" if d["hotspot_active"] else "off", "meta"))
        self.body.append(head)

        if not d.get("dnsmasq"):
            self.body.append(label("install  dnsmasq  to share a connection over Wi-Fi",
                                   "hint-dim"))
            return

        name = d["hs_ssid"]
        if d["hotspot_active"]:
            row = hbox(6)
            row.append(label(name, "meta"))
            row.append(Gtk.Box(hexpand=True))
            psk = d.get("hs_psk", "")
            if psk:
                row.append(icon_button("  QR", css="pill",
                                       on_click=lambda: self._qr_dialog(name, psk)))
            row.append(icon_button("Stop", css="pill danger", on_click=self._hotspot_stop))
            self.body.append(row)
        else:
            self._hs_ssid = Gtk.Entry(text=name, placeholder_text="SSID")
            self._hs_pw = Gtk.Entry(placeholder_text="password (min 8)", visibility=False)
            fields = vbox(4)
            fields.append(self._hs_ssid)
            fields.append(self._hs_pw)
            self.body.append(fields)
            row = hbox(6)
            row.append(Gtk.Box(hexpand=True))
            row.append(icon_button("Start hotspot", css="pill accent",
                                   on_click=self._hotspot_start))
            self.body.append(row)

    # -- actions ------------------------------------------
    def _request_radio(self, want_on, done):
        """Called by the header Toggle. `done()` re-arms the switch; it runs
        before the refresh so render()'s sync() sees the settled state."""
        self._note = ""

        def finished(res):
            done()
            if res.returncode != 0:
                self._note = (res.stderr or res.stdout).strip().splitlines()[-1:] or [""]
                self._note = self._note[0][:90]
            # the radio needs a moment to settle before nmcli reports the new
            # device state; the 2 s poll picks up whatever comes after that.
            after(500, self.refresh)
        run_async(["nmcli", "radio", "wifi", "on" if want_on else "off"],
                  finished, timeout=15)

    def _rescan(self):
        # `nmcli dev wifi rescan` only *triggers* the scan and returns at once;
        # results land ~2-3 s later, so reload after a short delay.
        self._busy(True)
        run_async(["nmcli", "dev", "wifi", "rescan"],
                  lambda _r: after(2500, self._after_quiet), timeout=15)

    def _disconnect(self):
        self._busy(True)
        run_async(["nmcli", "dev", "disconnect", self.dev], self._after)

    def _connect(self, ssid, sec, is_saved):
        if is_saved:
            self._busy(True)
            run_async(["nmcli", "connection", "up", "id", ssid], self._after)
            return
        if not sec or sec == "--":
            self._busy(True)
            run_async(["nmcli", "dev", "wifi", "connect", ssid], self._after)
            return
        form = vbox(6, "form")
        form.append(label(f"Password for {ssid}", "subtle"))
        e = Gtk.Entry(visibility=False, placeholder_text="password")
        e.connect("activate", lambda _e: self._do_connect_pw(ssid, e.get_text()))
        form.append(e)
        row = hbox(6)
        row.append(Gtk.Box(hexpand=True))
        row.append(icon_button("Cancel", css="pill quiet",
                               on_click=lambda: self._form.set_reveal_child(False)))
        row.append(icon_button("Connect", css="pill accent",
                               on_click=lambda: self._do_connect_pw(ssid, e.get_text())))
        form.append(row)
        self._form.set_child(form)
        self._form.set_reveal_child(True)
        e.grab_focus()

    def _do_connect_pw(self, ssid, pw):
        self._form.set_reveal_child(False)
        self._busy(True)
        run_async(["nmcli", "dev", "wifi", "connect", ssid, "password", pw], self._after)

    def _hotspot_start(self):
        s = self._hs_ssid.get_text().strip()
        p = self._hs_pw.get_text()
        if not s or len(p) < 8:
            self._note = "SSID required, password ≥ 8 chars"
            self.refresh()
            return
        self._busy(True)
        run_async(["nmcli", "device", "wifi", "hotspot", "ifname", self.dev,
                   "con-name", HOTSPOT_CON, "ssid", s, "password", p, "band", "bg"], self._after)

    def _hotspot_stop(self):
        self._busy(True)
        run_async(["nmcli", "connection", "down", HOTSPOT_CON], self._after)

    def _advanced(self):
        spawn(["nm-connection-editor"])
        self.dismiss()

    # -- QR ------------------------------------------
    def _show_qr(self):
        self._busy(True)
        run_async(["nmcli", "-w", "8", "device", "wifi", "show-password"], self._qr_from_show)

    def _qr_from_show(self, r):
        self._busy(False)
        if r.returncode != 0:
            self._note = "could not read current network password"
            self.refresh()
            return
        info = {}
        for ln in r.stdout.splitlines():
            if ":" in ln:
                k, v = ln.split(":", 1)
                info[k.strip().lower()] = v.strip()
        self._qr_dialog(info.get("ssid", ""), info.get("password", ""),
                        auth=info.get("security", "WPA"))

    def _qr_dialog(self, ssid, password, auth="WPA"):
        tex, err = qr.texture(qr.wifi_string(ssid, password, auth))
        dlg = Gtk.Window(title=f"QR · {ssid}", resizable=False)
        box = vbox(10, "card net")
        box.append(label(ssid, "title"))
        if tex:
            pic = Gtk.Picture.new_for_paintable(tex)
            pic.set_size_request(200, 200)
            pic.add_css_class("qr")
            box.append(pic)
            box.append(label("scan to join", "subtle"))
        else:
            box.append(label(err or "no QR renderer", "error"))
        b = icon_button("Close", css="pill", on_click=dlg.close)
        b.set_halign(Gtk.Align.CENTER)
        box.append(b)
        dlg.set_child(box)
        dlg.present()  # CSS is already applied to the default display in _build()

    # -- busy / refresh ------------------------------------------
    def _busy(self, on):
        """Counted, so an overlapping action cannot leave the spinner stuck --
        and so a re-render can restore the spinner if work is still running."""
        self._busy_n = max(0, self._busy_n + (1 if on else -1))
        sp = getattr(self, "_spinner", None)
        if sp:
            sp.start() if self._busy_n else sp.stop()

    def _after(self, res):
        self._busy(False)
        if getattr(res, "returncode", 0) != 0:
            msg = (res.stderr or res.stdout or "").strip().splitlines()
            self._note = msg[-1][:90] if msg else "command failed"
        else:
            self._note = ""
        after(400, self.refresh)

    def _after_quiet(self):
        self._busy(False)
        self.refresh()


if __name__ == "__main__":
    WifiPanel().run(None)
