#!/usr/bin/env python3
"""Night light quick popover.

UI chain:  Quick Settings › Night light ›  (or a right-click on the bar's brightness icon)
           ->  panels/launch night  ->  night.py  ->  waybar/scripts/nightlight.sh  ->  hyprsunset

Owns no state. The saved choices are ~/.local/state/nightlight/state.json (the model is
~/.config/controlpanel/nightlight_model.py, shared with Settings); on/off is the hyprsunset daemon.
The full page, with the preview and the schedule, is Settings › Night light (button at the bottom).

Built once and updated in place: Panel._apply() rebuilds the body, which would end a slider drag,
so render() runs only for the first load and later reads only update widgets. The sliders follow
the drag with the Quick Settings throttle (at most every 50 ms, newest value wins, one
nightlight.sh at a time per slider).
"""

import os
import subprocess
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _panel import Panel, Toggle, idle, label, hbox, vbox, icon_button, run  # noqa: E402

CP = os.path.expanduser("~/.config/controlpanel")
if CP not in sys.path:
    sys.path.append(CP)                       # appended: never shadows a panels module
import nightlight_model as NL  # noqa: E402

THROTTLE_MS = 50
TOUCH_HOLD = 1.5          # s: a slider just moved is not pulled back by a slower read


def detached(argv):
    """Start an app that outlives the card, without the layer-shell LD_PRELOAD from `launch`."""
    env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
    try:
        subprocess.Popen(argv, start_new_session=True, env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


class _Latest:
    """One worker per key, newest request wins (same idea as qs.run_latest): a drag queues a value
    every 50 ms and nightlight.sh calls must not land out of order."""

    def __init__(self):
        self.pending, self.running, self.lock = {}, set(), threading.Lock()

    def run(self, key, argv, on_done=None):
        with self.lock:
            self.pending[key] = (argv, on_done)
            if key in self.running:
                return
            self.running.add(key)

        def worker():
            while True:
                with self.lock:
                    item = self.pending.pop(key, None)
                    if item is None:
                        self.running.discard(key)
                        return
                r = run(item[0], 5)
                if item[1]:
                    idle(item[1], r)
        threading.Thread(target=worker, daemon=True).start()


class NightPanel(Panel):
    app_id = "dev.hypr.panel.night"
    title = "Night light"
    width = 340

    def __init__(self):
        super().__init__()
        self.toggle = Toggle(self._power)
        self.latest = _Latest()
        self.d = {}
        self.ui = None
        self._sync = False
        self._touched = {}            # key -> monotonic time of the last user move
        self._want = {}               # key -> value waiting for the throttle
        self._timer = {}

    def header_extra(self):
        return self.toggle.widget

    # -- data (worker thread) --------------------------------------------------------------
    def load_data(self):
        return NL.live()

    # -- render once, then update in place -------------------------------------------------
    def render(self, d):
        if self.ui is None:
            self.ui = self._build_ui()
        self.body.append(self.ui)
        self._update(d)

    def _build_ui(self):
        box = vbox(10)
        self.state_lbl = label("", "subtle")
        box.append(self.state_lbl)

        box.append(label("WARMTH", "qs-section"))
        top = hbox(8, "slider-row qs")    # .qs only here: QS slider look, but
        # `.qs button` would also strip the pills below
        self.k_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, NL.K_MIN, NL.K_MAX, 100)
        self.k_scale.set_inverted(True)            # cooler on the left, warmer on the right
        self.k_scale.set_draw_value(False)
        self.k_scale.set_hexpand(True)
        for _p, _l, k, _d in NL.PRESETS:
            self.k_scale.add_mark(k, Gtk.PositionType.BOTTOM, None)
        self.k_scale.set_tooltip_text("Drag right for warmer. Moving it turns night light on.")
        self.k_scale.connect("value-changed", lambda s: self._moved("k", round(s.get_value() / 100) * 100))
        self.k_lbl = label("", "slider-pct", xalign=1.0)
        self.k_lbl.set_width_chars(7)
        top.append(self.k_scale)
        top.append(self.k_lbl)
        box.append(top)
        ends = hbox(0)
        ends.append(label("Cooler", "subtle"))
        ends.append(Gtk.Box(hexpand=True))
        ends.append(label("Warmer", "subtle"))
        box.append(ends)
        self.readout = label("", "subtle")
        box.append(self.readout)

        chips = Gtk.Grid(column_spacing=6, row_spacing=6, column_homogeneous=True)  # 2 x 2: four
        self.chips = {}                                     # in a row overflow the 340 px card
        for i, (pid, lab, k, desc) in enumerate(NL.PRESETS):
            b = icon_button(f"{lab} · {k} K", f"{k} K: {desc}", css="pill",
                            on_click=lambda k=k: self._preset(k))
            b.get_child().set_use_markup(True)
            self.chips[pid] = (b, f"{lab} · {k} K")
            chips.attach(b, i % 2, i // 2, 1, 1)
        box.append(chips)

        box.append(label("DIM", "qs-section"))
        row = hbox(8, "slider-row qs")
        self.dim_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, NL.DIM_MIN, NL.DIM_MAX, 5)
        self.dim_scale.set_draw_value(False)
        self.dim_scale.set_hexpand(True)
        self.dim_scale.set_tooltip_text("Lowers every colour while night light is on; "
                                        "also works on the HDMI screen")
        self.dim_scale.connect("value-changed", lambda s: self._moved("dim", round(s.get_value() / 5) * 5))
        self.dim_lbl = label("", "slider-pct", xalign=1.0)
        self.dim_lbl.set_width_chars(7)
        row.append(self.dim_scale)
        row.append(self.dim_lbl)
        box.append(row)

        box.append(label("SCHEDULE", "qs-section"))
        self.sched_lbl = label("", "subtle")
        box.append(self.sched_lbl)

        box.append(Gtk.Separator())
        foot = hbox(6)
        foot.append(Gtk.Box(hexpand=True))
        foot.append(icon_button("Night light settings…", "Settings › Night light: preview, "
                                "schedule times, every option", css="pill",
                                on_click=self._settings))
        box.append(foot)
        return box

    def _update(self, d):
        self.d = d or {}
        avail = bool(self.d.get("available"))
        on = bool(self.d.get("on"))
        k, dim = self.d.get("warm_k", NL.DEFAULTS["warm_k"]), self.d.get("dim", 100)
        self.toggle.sync(on, sensitive=avail,
                         tooltip=None if avail else "Needs hyprsunset:  sudo pacman -S hyprsunset")
        if not avail:
            self.state_lbl.set_text("Not installed: needs hyprsunset (sudo pacman -S hyprsunset)")
        elif on:
            shown = self.d.get("kelvin") or k
            g = self.d.get("gamma")
            self.state_lbl.set_text(f"On · {shown} K" + (f" · dimmed to {g} %" if g and g < 100 else ""))
        else:
            self.state_lbl.set_text(f"Off · turns on at {k} K" + (f", {dim} %" if dim < 100 else ""))
        now = GLib.get_monotonic_time() / 1e6
        self._sync = True
        try:
            if now - self._touched.get("k", 0) > TOUCH_HOLD:
                self.k_scale.set_value(k)
            if now - self._touched.get("dim", 0) > TOUCH_HOLD:
                self.dim_scale.set_value(dim)
        finally:
            self._sync = False
        self._labels(int(self.k_scale.get_value()), int(self.dim_scale.get_value()))
        self.sched_lbl.set_text(NL.schedule_text(NL.clean(self.d)))
        for w in (self.k_scale, self.dim_scale, *[b for b, _l in self.chips.values()]):
            w.set_sensitive(avail)

    def _labels(self, k, dim):
        k = round(k / 100) * 100
        self.k_lbl.set_text(f"{k} K")
        self.dim_lbl.set_text("off" if dim >= 100 else f"{dim} %")
        self.readout.set_text(f"{NL.preset_label(k)} · {NL.strength_text(k)}")
        cur = NL.preset_for(k)
        for pid, (b, lab) in self.chips.items():
            b.get_child().set_markup(f"<b>{lab}</b>" if pid == cur else GLib.markup_escape_text(lab))

    # -- actions ---------------------------------------------------------------------------
    def _moved(self, key, v):
        if self._sync:
            return
        self._touched[key] = GLib.get_monotonic_time() / 1e6
        self._want[key] = int(v)
        k = self._want.get("k", int(self.k_scale.get_value()))
        self._labels(k, int(self.dim_scale.get_value()))
        if not self._timer.get(key):                 # throttle: at most one call per 50 ms
            self._flush(key)
            self._timer[key] = GLib.timeout_add(THROTTLE_MS, self._tick, key)

    def _tick(self, key):
        if key in self._want:
            self._flush(key)
            return True                              # keep ticking while values keep coming
        self._timer[key] = 0
        return False

    def _flush(self, key):
        v = self._want.pop(key, None)
        if v is None:
            return
        argv = [NL.SCRIPT, "set" if key == "k" else "dim", str(v)]
        self.latest.run(key, argv, lambda _r: self._reload())

    def _preset(self, k):
        self._sync = True
        self.k_scale.set_value(k)
        self._sync = False
        self._touched["k"] = GLib.get_monotonic_time() / 1e6
        self._labels(k, int(self.dim_scale.get_value()))
        self.latest.run("k", [NL.SCRIPT, "set", str(k)], lambda _r: self._reload())

    def _power(self, want_on, done):
        def finished(_r):
            done()
            self._reload()
        self.latest.run("power", [NL.SCRIPT, "power", "on" if want_on else "off"], finished)

    def _reload(self):
        def worker():
            d = NL.live()
            idle(self._update, d)
        threading.Thread(target=worker, daemon=True).start()

    def _settings(self):
        detached([os.path.join(CP, "controlpanel"), "--page", "Night light"])   # before dismiss
        self.dismiss()


if __name__ == "__main__":
    NightPanel().run(None)
