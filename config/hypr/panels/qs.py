#!/usr/bin/env python3
"""Quick Settings -- the Arch-logo button's control centre (Waybar `custom/qs`, far right of the pill).

    ~/.config/hypr/panels/launch qs

One wide card, three columns, plus a search that replaces the columns while it has text:

    [avatar] name · uptime     [ search settings, apps, controls ]      Looks  Settings  Lock  Power
    CONTROLS (10 tiles)  |  SOUND & SCREEN (sliders) · MEDIA · DEVICES  |  SYSTEM · NOTIFICATIONS

Built on _panel.Panel (bare window + layer shell, one-shot process, click-away / Esc / SIGTERM fade).
Unlike the other panels it never tears its body down: the layout is built once in _build() and
every refresh (on open, after an action, every 3 s) updates the widgets in place, so the search box
keeps its text and focus and a slider being dragged is not yanked back. qs_data.py holds every read
(no GTK; `python3 qs_data.py` prints it all) and the search tables. Every action is an existing
command or script; the panel owns no state except the notification "seen" marks (see qs_data).
"""

import os
import shlex
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _panel as P                                   # noqa: E402
import qs_data as D                                  # noqa: E402
from gi.repository import Gtk, Gdk, GLib, Gio, Pango, GdkPixbuf  # noqa: E402

HOME = os.path.expanduser("~")
SCRIPTS = D.SCRIPTS
WB = D.WB
CP = D.CP
REFRESH_MS = 3000
TOUCH_HOLD = 1.5          # s: a slider the user just moved is not re-synced from the system

# Nerd Font glyphs (Material Design range)
G = {"wifi": "󰤨", "wifi_off": "󰤮", "eth": "󰈀", "bt": "󰂯", "bt_off": "󰂲", "dnd": "󰂛",
     "bell": "󰂚", "night": "󰖔", "awake": "󰅶", "power": "󰓅", "balanced": "󰾅", "saver": "󰾆",
     "game": "󰊴", "layout": "󰍹", "clip": "󰅇", "calc": "󰃬", "vol": "󰕾", "vol_mute": "󰝟",
     "mic": "󰍬", "mic_mute": "󰍭", "bright": "󰃠", "prev": "󰒮", "play": "󰐊", "pause": "󰏤",
     "next": "󰒭", "music": "󰝚", "looks": "󰸉", "gear": "󰒓", "lock": "󰌾", "off": "󰐥",
     "chev": "󰅀", "arrow": "󰅂", "x": "󰅖", "upd": "󰚰", "ok": "󰄬", "warn": "󰀪",
     "disk": "󰋊", "headset": "󰋋", "mouse": "󰍽", "keyboard": "󰌌", "battery": "󰁹",
     "search": "󰍉", "app": "󰀻", "setting": "󰒓", "control": "󰔡", "refresh": "󰑐",
     "back": "󰅁", "image": "󰋩", "text": "󰦨", "laptop": "󰌢", "mirror": "󰑤", "ext": "󰍹",
     "external": "󰃟", "plus": "󰐕", "minus": "󰍴", "rate": "󰑐", "timer": "󰔛", "infinity": "󰛤", "sleep": "󰒲"}

DEVICE_GLYPH = {"headset": G["headset"], "headphones": G["headset"], "mouse": G["mouse"],
                "keyboard": G["keyboard"], "speakers": "󰓃", "phone": "󰏲",
                "gaming-input": G["game"], "tablet": "󰓶", "touchpad": "󰟸"}
POWER_NEXT = {"power-saver": "balanced", "balanced": "performance", "performance": "power-saver"}
POWER_TEXT = {"power-saver": "Power saver", "balanced": "Balanced", "performance": "Performance"}

# In-place pages (2026-12-12): the CONTROLS column flips into one of these instead of opening a
# separate card. EMBED pages are the bar-icon panels themselves (_panel.Panel.embed), imported on
# first use so QS's cold start doesn't pay for them; the rest are built here.
EMBED = {"wifi": ("Wi-Fi", "wifi", "WifiPanel"),
         "bt": ("Bluetooth", "bt", "BtPanel"),
         "night": ("Night light", "night", "NightPanel")}
NATIVE_TITLE = {"power": "Power mode", "awake": "Keep awake", "layout": "Screen layout",
                "clip": "Clipboard", "calc": "Calculator"}
PAGE_SLIDE_MS = 180
POWER_INFO = [("power-saver", G["saver"], "Power saver", "Lower clocks: longer battery, quieter fan"),
              ("balanced", G["balanced"], "Balanced", "The default: full speed only when needed"),
              ("performance", G["power"], "Performance", "Highest clocks: more heat and fan noise")]
AWAKE_INFO = [("off", G["sleep"], "Off", "Lock and sleep on idle as usual"),
              ("30", G["timer"], "30 minutes", None),
              ("60", G["timer"], "1 hour", None),
              ("120", G["timer"], "2 hours", None),
              ("on", G["infinity"], "Until I turn it off", "No auto-lock, no idle sleep")]
# (status profile name, glyph, title, argv tail after monitors/, needs an external screen)
LAYOUTS = [("extend-right", G["ext"], "Extend — external right", ["monitor-profile", "extend-right"], True),
           ("extend-left", G["ext"], "Extend — external left", ["monitor-profile", "extend-left"], True),
           ("extend-top", G["ext"], "Extend — external above", ["monitor-profile", "extend-top"], True),
           ("extend-bottom", G["ext"], "Extend — external below", ["monitor-profile", "extend-bottom"], True),
           ("external", G["external"], "External only", ["monitor-profile", "external"], True),
           ("laptop", G["laptop"], "Laptop only", ["monitor-profile", "laptop"], False),
           ("mirror", G["mirror"], "Mirror", ["monitor-mirror", "toggle"], True)]
# these keep the same screens, so the page stays open and re-reads the status
TUNES = [(G["plus"], "Scale +", "Bigger: focused screen", ["monitor-scale"]),
         (G["minus"], "Scale −", "Smaller: focused screen", ["monitor-scale", "--reverse"]),
         (G["rate"], "Refresh rate +", "Next rate: focused screen", ["monitor-rate"])]


# --------------------------------------------------------------------------- small helpers
def detached(argv):
    """Start a program that must outlive the panel, WITHOUT the layer-shell LD_PRELOAD that
    `launch` put in our environment (it would be inherited by every app started from here)."""
    env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
    try:
        subprocess.Popen(argv, start_new_session=True, env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def run_clean(argv, on_done=None, data=None, timeout=20, capture=True):
    """Run argv off the main loop without `launch`'s LD_PRELOAD, optionally feeding `data` (bytes)
    on stdin; on_done(CompletedProcess or None) runs on the main loop. capture=False for a
    command that leaves a child running (wl-copy): a child holding our pipe would make run()
    wait for it."""
    env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
    sink = subprocess.PIPE if capture else subprocess.DEVNULL

    def worker():
        try:
            r = subprocess.run(argv, input=data, env=env, stdout=sink, stderr=sink,
                               timeout=timeout, start_new_session=not capture)
        except (OSError, subprocess.SubprocessError):
            r = None
        if on_done:
            P.idle(on_done, r)
    threading.Thread(target=worker, daemon=True).start()


def copy_bytes(data, on_done=None):
    """Put bytes on the Wayland clipboard. wl-copy forks a server and the parent returns once it
    has read stdin, so this finishes quickly and the copy outlives the panel."""
    run_clean(["wl-copy"], on_done, data=data, timeout=5, capture=False)


def waybar_signal(*nums):
    for n in nums:
        P.run(["pkill", f"-RTMIN+{n}", "-x", "waybar"], 2)


_pending = {}                 # key -> (argv, on_done): the newest request not yet run
_running = set()              # keys whose worker thread is alive
_latest_lock = threading.Lock()


def run_latest(key, argv, on_done=None):
    """Run argv off the main loop, one at a time per `key`, skipping to the newest request: a
    slider drag queues a value every 50 ms, and parallel wpctl calls could otherwise land out of
    order and leave an older value set."""
    with _latest_lock:
        _pending[key] = (argv, on_done)
        if key in _running:
            return                # the running worker picks this one up next
        _running.add(key)

    def worker():
        while True:
            with _latest_lock:
                item = _pending.pop(key, None)
                if item is None:
                    _running.discard(key)
                    return
            r = P.run(item[0], 5)
            if item[1]:
                P.idle(item[1], r)
    threading.Thread(target=worker, daemon=True).start()


def lbl(text="", css=None, ellipsize=True, xalign=0.0, lines=1):
    lb = Gtk.Label(label=text, xalign=xalign)
    if ellipsize:
        lb.set_ellipsize(Pango.EllipsizeMode.END)
        lb.set_max_width_chars(1)        # natural width ~0: long text never widens the card
        lb.set_hexpand(True)
        if lines > 1:
            lb.set_wrap(True)
            lb.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lb.set_lines(lines)
    if css:
        for c in css.split():
            lb.add_css_class(c)
    return lb


def classes(w, on=(), off=()):
    for c in on:
        w.add_css_class(c)
    for c in off:
        w.remove_css_class(c)


def clear(box):
    while (c := box.get_first_child()) is not None:
        box.remove(c)


def awake_text(d):
    """Keep awake's state line: how long a timed hold has left, else what it does."""
    end = d.get("awake_until")
    if not end:
        return "On · no auto-lock"
    left = max(0, int(end - time.time()))
    if left >= 3600:
        return f"On · {left // 3600} h {left % 3600 // 60:02d} min left"
    return f"On · {max(1, left // 60)} min left"


def fmt_time(s):
    s = int(s)
    return f"{s // 60}:{s % 60:02d}"


def square(pb, px):
    """Centre-crop a pixbuf to a square and scale it to px (a Gtk.Picture's natural size is its
    picture's, so a fixed-size cover image is cropped here and shown in a Gtk.Image)."""
    w, h = pb.get_width(), pb.get_height()
    s = min(w, h)
    sub = pb.new_subpixbuf((w - s) // 2, (h - s) // 2, s, s)
    return sub.scale_simple(px, px, GdkPixbuf.InterpType.BILINEAR)


def texture(path, px):
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, px * 3, px * 3, True)
        return Gdk.Texture.new_for_pixbuf(square(pb, px))
    except (GLib.Error, TypeError):
        return None


# --------------------------------------------------------------------------- a tile
class Tile:
    """A toggle / launcher tile: round glyph, name, state line; optionally a split `›` arrow."""

    def __init__(self, tid, name, glyph, on_click, on_arrow=None):
        self.id = tid
        self.box = Gtk.Box(css_classes=["tile"], hexpand=True)
        self.btn = Gtk.Button(css_classes=["tile-main"], hexpand=True)
        inner = P.hbox(10)
        self.icon = lbl(glyph, "tile-icon", ellipsize=False, xalign=0.5)
        self.icon.set_valign(Gtk.Align.CENTER)
        txt = P.vbox(1)
        txt.set_valign(Gtk.Align.CENTER)
        self.name = lbl(name, "tile-name")
        self.state = lbl("", "tile-state")
        txt.append(self.name)
        txt.append(self.state)
        inner.append(self.icon)
        inner.append(txt)
        self.btn.set_child(inner)
        self.btn.connect("clicked", lambda _b: on_click())
        self.box.append(self.btn)
        if on_arrow:
            arrow = Gtk.Button(label=G["arrow"], css_classes=["tile-arrow"])
            arrow.set_tooltip_text(f"{name}: more (opens here)")
            arrow.connect("clicked", lambda _b: on_arrow())
            self.box.append(arrow)

    def set(self, state, on=False, glyph=None, busy=False):
        self.state.set_text(state)
        if glyph:
            self.icon.set_text(glyph)
        classes(self.box, on=["on"] if on else [], off=[] if on else ["on"])
        classes(self.box, on=["busy"] if busy else [], off=[] if busy else ["busy"])


# --------------------------------------------------------------------------- a slider row
class Slider:
    def __init__(self, glyph, lo, hi, on_change, on_icon=None, devices=False, mark=None):
        self.on_change = on_change
        self.touched = 0.0
        self._sync = False
        self._timer = 0
        self.row = P.vbox(4)
        top = P.hbox(8, "slider-row")
        self.icon = Gtk.Button(label=glyph, css_classes=["slider-icon"])
        if on_icon:
            self.icon.connect("clicked", lambda _b: on_icon())
        else:
            self.icon.set_can_target(False)
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, 1)
        self.scale.set_hexpand(True)
        self.scale.set_draw_value(False)
        if mark is not None:
            self.scale.add_mark(mark, Gtk.PositionType.BOTTOM, None)
        self.scale.connect("value-changed", self._changed)
        self.pct = lbl("", "slider-pct", ellipsize=False, xalign=1.0)
        self.pct.set_width_chars(4)
        top.append(self.icon)
        top.append(self.scale)
        top.append(self.pct)
        self.revealer = None
        if devices:
            self.chev = Gtk.Button(label=G["chev"], css_classes=["slider-chev"])
            self.chev.set_tooltip_text("Choose the device")
            self.chev.connect("clicked", self._toggle_devices)
            top.append(self.chev)
            self.list = P.vbox(2, "dev-list")
            self.revealer = Gtk.Revealer(child=self.list, reveal_child=False,
                                         transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                         transition_duration=120)
        self.row.append(top)
        if self.revealer:
            self.row.append(self.revealer)
        self._dev_sig = None

    def _toggle_devices(self, _b):
        open_ = not self.revealer.get_reveal_child()
        self.revealer.set_reveal_child(open_)
        classes(self.chev, on=["open"] if open_ else [], off=[] if open_ else ["open"])

    # Throttle, not debounce (2026-12-10): a debounce restarted its timer on every step, so
    # nothing was applied until the drag paused and the sound / screen trailed the handle.
    # Now a drag applies at most every THROTTLE_MS (first step at once) and the last value always
    # lands THROTTLE_MS after the last step; `final` tells on_change which call is the last one
    # (Waybar is signalled only then, not on every step).
    THROTTLE_MS = 50

    def _changed(self, sc):
        self.pct.set_text(f"{int(sc.get_value())}%")
        if self._sync:
            return
        now = time.monotonic()
        self.touched = now
        if now - getattr(self, "_last_fire", 0.0) >= self.THROTTLE_MS / 1000:
            self._last_fire = now
            self.on_change(int(sc.get_value()), False)
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(self.THROTTLE_MS, self._fire)

    def _fire(self):
        self._timer = 0
        self._last_fire = time.monotonic()
        self.on_change(int(self.scale.get_value()), True)
        return GLib.SOURCE_REMOVE

    def set(self, value, muted=False, glyph=None, glyph_muted=None):
        if glyph:
            self.icon.set_label(glyph_muted if muted and glyph_muted else glyph)
        classes(self.row, on=["muted"] if muted else [], off=[] if muted else ["muted"])
        if value is None:
            self.row.set_sensitive(False)
            self.pct.set_text("–")
            return
        self.row.set_sensitive(True)
        if time.monotonic() - self.touched < TOUCH_HOLD:
            return
        self._sync = True
        self.scale.set_value(value)
        self._sync = False
        self.pct.set_text(f"{value}%")

    def set_devices(self, items, current, on_pick):
        """items = [(name, description)]; rebuilt only when the list or the default changes."""
        sig = (tuple(items), current)
        if sig == self._dev_sig:
            return
        self._dev_sig = sig
        clear(self.list)
        for name, desc in items:
            b = Gtk.Button(css_classes=["dev-row"])
            h = P.hbox(8)
            h.append(lbl(G["ok"] if name == current else " ", "dev-check", ellipsize=False))
            h.append(lbl(desc, "dev-name"))
            b.set_child(h)
            if name == current:
                b.add_css_class("current")
            b.connect("clicked", lambda _b, n=name: on_pick(n))
            self.list.append(b)


# --------------------------------------------------------------------------- the panel
class QuickSettings(P.Panel):
    title = ""
    width = 1090
    follow_cursor = True
    hover = "--hover" in sys.argv     # opened by qs-hover (2026-12-10): _panel.Panel hover mode

    def __init__(self):
        super().__init__()
        self.data = None
        self._busy = set()
        self._apps = None
        self._notes_sig = None
        self._sys_sig = None
        self._dev_sig = None
        self._media_sig = None
        self._avatar_done = False
        self._hits = []
        self._loading = False
        self._again = False
        self._page = None          # name of the page the CONTROLS column shows, or None
        self._page_w = None        # its widget in self.ctl
        self._page_obj = None      # an embedded _panel.Panel (wifi / bt / night), to detach()
        self._page_seq = 0         # stack child names + stale-read guard for native pages
        self._calc_timer = 0

    # ---------------------------------------------------------------- data
    def refresh(self, *_):
        """One read in flight at a time. The 3 s tick and every action call this; without the
        guard a slow read (bluetoothctl can take seconds) finishing after a newer one painted
        the older state over it. A request made meanwhile is coalesced into one re-read."""
        if self._loading:
            self._again = True
            return
        self._loading = True
        super().refresh()

    def load_data(self):
        d = D.read_all()
        if not self._avatar_done and d["user"]["avatar"]:
            try:   # decode + scale off the main loop (the picture is ~1 MB)
                d["_avatar_pb"] = square(GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    d["user"]["avatar"], 160, 160, True), 88)
            except GLib.Error:
                pass
        return d

    def _apply(self, data):                 # in place: never tears the layout down
        self._loading = False
        if self._again and not self._closing:
            self._again = False
            self.refresh()
        if self._closing or not isinstance(data, dict) or data.get("_error"):
            return False
        self.data = data
        try:
            self._fill(data)
        except Exception as exc:  # noqa: BLE001
            print("qs: render failed:", exc, file=sys.stderr)
        return False

    def _tick(self):
        if self._closing:
            return GLib.SOURCE_REMOVE
        self.refresh()
        return GLib.SOURCE_CONTINUE

    def _media_tick(self):
        if self._closing:
            return GLib.SOURCE_REMOVE

        def worker():
            m = D.read_media()
            P.idle(self._fill_media, m)
        threading.Thread(target=worker, daemon=True).start()
        return GLib.SOURCE_CONTINUE

    # ---------------------------------------------------------------- build
    def _build(self):
        super()._build()
        self.card.add_css_class("qs")
        head = self.card.get_first_child()          # Panel's title row: unused here
        head.set_visible(False)
        clear(self.body)
        self.body.set_spacing(14)
        self.body.append(self._build_header())
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE,
                               transition_duration=100, vhomogeneous=True, hhomogeneous=True)
        self.stack.add_named(self._build_columns(), "main")
        self.stack.add_named(self._build_results(), "search")
        self.body.append(self.stack)
        self.search.grab_focus()
        GLib.timeout_add(REFRESH_MS, self._tick)
        GLib.timeout_add(1000, self._media_tick)

    def _build_header(self):
        h = P.hbox(12, "qs-head")
        self.avatar = Gtk.Image(pixel_size=44, css_classes=["avatar"])
        frame = Gtk.Box(css_classes=["avatar-frame"], valign=Gtk.Align.CENTER)
        frame.set_overflow(Gtk.Overflow.HIDDEN)
        frame.append(self.avatar)
        h.append(frame)
        who = P.vbox(0)
        who.set_valign(Gtk.Align.CENTER)
        self.who = lbl("", "qs-user")
        self.up = lbl("", "subtle qs-uptime")
        who.append(self.who)
        who.append(self.up)
        who.set_size_request(180, -1)
        who.set_hexpand(False)                  # the search takes the spare width
        h.append(who)

        self.search = Gtk.SearchEntry(placeholder_text="Search settings, apps and controls…",
                                      hexpand=True, valign=Gtk.Align.CENTER,
                                      css_classes=["qs-search"])
        self.search.set_key_capture_widget(self.win)
        self.search.connect("search-changed", self._search_changed)
        self.search.connect("activate", lambda _e: self._open_hit(0))
        self.search.connect("stop-search", lambda _e: self._escape())
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._search_key)
        self.search.add_controller(keys)
        h.append(self.search)

        for glyph, tip, argv in (
                (G["looks"], "Looks — themes & wallpapers", [os.path.join(CP, "looks")]),
                (G["gear"], "Settings", [os.path.join(CP, "controlpanel")]),
                (G["lock"], "Lock the screen", ["loginctl", "lock-session"]),
                (G["off"], "Power — log out, reboot, shut down", ["wlogout"])):
            b = Gtk.Button(label=glyph, css_classes=["head-btn"], valign=Gtk.Align.CENTER)
            b.set_tooltip_text(tip)
            b.connect("clicked", lambda _b, a=argv: self._launch(a))
            h.append(b)
        return h

    def _column(self, title, css):
        col = P.vbox(8, f"qs-col {css}")
        col.append(lbl(title, "qs-section"))
        return col

    def _build_columns(self):
        cols = P.hbox(18, "qs-cols")
        cols.set_homogeneous(False)

        # -- 1: controls ------------------------------------------------------------------
        # The column is a stack: the tiles, or the page of one control (2026-12-12). A toggle's
        # click toggles and its › opens the page; a launcher's click opens its page (they used to
        # open a separate card / rofi menu and close QS). The stack is homogeneous and the page
        # scrolls, so a flip never resizes the card.
        c1 = P.vbox(8, "qs-col col-controls")
        grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True)
        self.tiles = {}
        pg = self._open_page
        specs = [
            ("net", "Network", G["wifi"], self._t_net, lambda: pg("wifi")),
            ("bt", "Bluetooth", G["bt"], self._t_bt, lambda: pg("bt")),
            # one theme per row: connections · focus · screen · performance · tools
            ("dnd", "Do not disturb", G["bell"], self._t_dnd, None),
            ("awake", "Keep awake", G["awake"], self._t_awake, lambda: pg("awake")),
            ("night", "Night light", G["night"], self._t_night, lambda: pg("night")),
            ("layout", "Screen layout", G["layout"], lambda: pg("layout"), None),
            ("power", "Power mode", G["power"], self._t_power, lambda: pg("power")),
            ("game", "Game mode", G["game"], self._t_game, None),
            ("clip", "Clipboard", G["clip"], lambda: pg("clip"), None),
            ("calc", "Calculator", G["calc"], lambda: pg("calc"), None),
        ]
        for i, (tid, name, glyph, click, arrow) in enumerate(specs):
            t = Tile(tid, name, glyph, click, arrow)
            self.tiles[tid] = t
            grid.attach(t.box, i % 2, i // 2, 1, 1)
        self.tiles["clip"].set("History  ·  SUPER+V")
        self.tiles["calc"].set("Quick sums")
        tiles = P.vbox(8)
        tiles.append(lbl("CONTROLS", "qs-section"))
        tiles.append(grid)
        self.ctl = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT,
                             transition_duration=PAGE_SLIDE_MS, vexpand=True,
                             vhomogeneous=True, hhomogeneous=True)
        self.ctl.add_named(tiles, "tiles")
        c1.append(self.ctl)
        c1.set_size_request(400, -1)
        cols.append(c1)

        # -- 2: sound & screen, media, devices ---------------------------------------------
        c2 = self._column("SOUND & SCREEN", "col-sound")
        self.vol = Slider(G["vol"], 0, 150, self._set_vol, on_icon=self._mute_vol,
                          devices=True, mark=100)
        self.mic = Slider(G["mic"], 0, 150, self._set_mic, on_icon=self._mute_mic,
                          devices=True, mark=100)
        self.bright = Slider(G["bright"], 1, 100, self._set_bright)
        self.vol.icon.set_tooltip_text("Mute / unmute output")
        self.mic.icon.set_tooltip_text("Mute / unmute microphone")
        # intel_backlight = the laptop's own panel; an HDMI screen has no backlight to drive
        self.bright.row.set_tooltip_text("Laptop screen brightness")
        for s in (self.vol, self.mic, self.bright):
            c2.append(s.row)

        c2.append(lbl("MEDIA", "qs-section gap-top"))
        self.media = P.hbox(12, "media-card")
        self.art = Gtk.Image(pixel_size=64, css_classes=["art"])
        art_frame = Gtk.Box(css_classes=["art-frame"], valign=Gtk.Align.CENTER)
        art_frame.set_overflow(Gtk.Overflow.HIDDEN)
        self.art_glyph = lbl(G["music"], "art-glyph", ellipsize=False, xalign=0.5)
        self.art_glyph.set_size_request(64, 64)
        art_frame.append(self.art_glyph)
        art_frame.append(self.art)
        self.media.append(art_frame)
        mv = P.vbox(3)
        mv.set_hexpand(True)
        mv.set_valign(Gtk.Align.CENTER)
        self.m_title = lbl("", "m-title")
        self.m_artist = lbl("", "subtle m-artist")
        btns = P.hbox(6)
        self.m_player = lbl("", "m-player")
        self.m_player.set_hexpand(True)
        btns.append(self.m_player)
        for glyph, cmd in ((G["prev"], "previous"), (G["play"], "play-pause"), (G["next"], "next")):
            b = Gtk.Button(label=glyph, css_classes=["m-btn"])
            b.connect("clicked", lambda _b, c=cmd: self._media_cmd(c))
            if cmd == "play-pause":
                b.add_css_class("m-play")
                self.m_playbtn = b
            btns.append(b)
        self.m_progress = Gtk.ProgressBar(css_classes=["m-progress"])
        self.m_time = lbl("", "subtle m-time", ellipsize=False)
        prog = P.hbox(8)
        self.m_progress.set_hexpand(True)
        self.m_progress.set_valign(Gtk.Align.CENTER)
        prog.append(self.m_progress)
        prog.append(self.m_time)
        self.m_progrow = prog
        mv.append(self.m_title)
        mv.append(self.m_artist)
        mv.append(btns)
        mv.append(prog)
        self.media.append(mv)
        self.no_media = lbl(f"{G['music']}  Nothing playing", "subtle no-media", xalign=0.5)
        c2.append(self.media)
        c2.append(self.no_media)

        self.dev_title = lbl("DEVICES", "qs-section gap-top")
        self.devices = P.vbox(6, "devices")
        c2.append(self.dev_title)
        c2.append(self.devices)
        c2.set_size_request(320, -1)
        cols.append(c2)

        # -- 3: notifications ---------------------------------------------------------------
        # SYSTEM first (updates, failed units, disk), then the notifications under their own
        # heading, so "Clear all" sits with the list it clears
        c3 = self._column("SYSTEM", "col-notes")
        self.sys_card = P.vbox(6, "sys-card")
        c3.append(self.sys_card)
        top = P.hbox(8, "notes-head")
        self.n_title = lbl("NOTIFICATIONS", "qs-section")
        self.n_title.set_hexpand(True)
        self.n_title.set_valign(Gtk.Align.CENTER)
        top.append(self.n_title)
        self.clear_btn = Gtk.Button(label="Clear all", css_classes=["small-btn"])
        self.clear_btn.connect("clicked", lambda _b: self._clear_notes())
        top.append(self.clear_btn)
        c3.append(top)
        self.notes = P.vbox(6, "notes")
        sc = Gtk.ScrolledWindow(vexpand=True, css_classes=["notes-scroll"])
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.set_overlay_scrolling(False)         # an overlay scrollbar covers the ✕ buttons
        sc.set_min_content_height(220)
        sc.set_child(self.notes)
        c3.append(sc)
        c3.set_size_request(300, -1)
        c3.set_hexpand(True)
        cols.append(c3)
        return cols

    def _build_results(self):
        box = P.hbox(18, "qs-results")
        self.res_cols = {}
        for key, title in (("controls", "CONTROLS"), ("settings", "SETTINGS"), ("apps", "APPS")):
            col = P.vbox(4, "qs-col")
            col.append(lbl(title, "qs-section"))
            lst = P.vbox(3)
            col.append(lst)
            col.set_hexpand(True)
            col.set_size_request(300, -1)
            self.res_cols[key] = lst
            box.append(col)
        return box

    # ---------------------------------------------------------------- fill
    def _fill(self, d):
        u = d["user"]
        self.who.set_text(u["name"])
        self.up.set_text(f"up {u['uptime']}" if u["uptime"] else "")
        if not self._avatar_done:
            pb = d.get("_avatar_pb")
            if pb is not None:
                self.avatar.set_from_paintable(Gdk.Texture.new_for_pixbuf(pb))
            self._avatar_done = True

        t = self.tiles
        n = d["net"]
        glyph = {"wifi": G["wifi"], "ethernet": G["eth"]}.get(n["kind"], G["wifi_off"])
        t["net"].set(n["name"], on=n["kind"] in ("wifi", "ethernet") and n["radio"], glyph=glyph,
                     busy="net" in self._busy)
        b = d["bt"]
        t["bt"].set(b["state"], on=b["powered"], glyph=G["bt"] if b["powered"] else G["bt_off"],
                    busy="bt" in self._busy)
        t["dnd"].set("On" if d["dnd"] else "Off", on=d["dnd"],
                     glyph=G["dnd"] if d["dnd"] else G["bell"], busy="dnd" in self._busy)
        nk = d["night"]
        if not nk.get("available", True):
            # nightlight.sh does nothing without hyprsunset: say so instead of a dead "Off"
            t["night"].set("Not installed", on=False)
            t["night"].btn.set_sensitive(False)
            t["night"].box.set_tooltip_text("Needs hyprsunset:  sudo pacman -S hyprsunset")
        else:
            t["night"].btn.set_sensitive(True)
            t["night"].box.set_tooltip_text(None)
            t["night"].set(f"On · {nk['kelvin']}K" if nk["on"] else "Off", on=nk["on"],
                           busy="night" in self._busy)
        t["awake"].set(awake_text(d) if d["awake"] else "Off", on=d["awake"],
                       busy="awake" in self._busy)
        pw = d["power"]
        t["power"].set(POWER_TEXT.get(pw, pw or "Unavailable"), on=pw not in (None, "balanced"),
                       glyph={"performance": G["power"], "power-saver": G["saver"]}
                       .get(pw, G["balanced"]), busy="power" in self._busy)
        t["game"].set("On" if d["game"] else "Off", on=d["game"], busy="game" in self._busy)
        t["layout"].set(d["layout"] or "Displays")

        a = d["audio"]
        self.vol.set(a["vol"], a["vol_mute"], G["vol"], G["vol_mute"])
        self.mic.set(a["mic"], a["mic_mute"], G["mic"], G["mic_mute"])
        self.vol.set_devices(a["sinks"], a["sink"], self._pick_sink)
        self.mic.set_devices(a["sources"], a["source"], self._pick_source)
        self.bright.set(d["bright"])

        if self._page in ("power", "awake"):
            self._mark_page(d)

        self._fill_media(d["media"])
        self._fill_devices(d["devices"])
        self._fill_system(d["system"])
        self._fill_notes(d["notes"])

    def _fill_media(self, m):
        if self._closing:
            return
        self.media.set_visible(m is not None)
        self.no_media.set_visible(m is None)
        if m is None:
            return
        self.m_title.set_text(m["title"] or m["player"])
        self.m_artist.set_text(m["artist"] or m["album"] or "")
        self.m_player.set_text(m["player"])
        self.m_playbtn.set_label(G["pause"] if m["status"] == "Playing" else G["play"])
        if m["length"] > 0:
            self.m_progrow.set_visible(True)
            self.m_progress.set_fraction(max(0.0, min(1.0, m["position"] / m["length"])))
            self.m_time.set_text(f"{fmt_time(m['position'])} / {fmt_time(m['length'])}")
        else:
            self.m_progrow.set_visible(False)
        if m["art"] != self._media_sig:
            self._media_sig = m["art"]
            tex = texture(m["art"], 128) if m["art"] else None
            self.art.set_from_paintable(tex)
            self.art.set_visible(tex is not None)
            self.art_glyph.set_visible(tex is None)

    def _fill_devices(self, devs):
        sig = tuple((x["name"], x["percent"]) for x in devs)
        if sig == self._dev_sig:
            return
        self._dev_sig = sig
        clear(self.devices)
        self.dev_title.set_visible(bool(devs))
        self.devices.set_visible(bool(devs))
        for x in devs:
            h = P.hbox(8, "device")
            h.append(lbl(DEVICE_GLYPH.get(x["kind"], G["battery"]), "dev-glyph", ellipsize=False))
            h.append(lbl(x["name"], "dev-label"))      # expands: the % sits at the far right
            pct = lbl(f"{x['percent']}%", "dev-pct", ellipsize=False)
            if x["percent"] <= 20:
                pct.add_css_class("low")
            h.append(pct)
            self.devices.append(h)

    def _fill_system(self, s):
        u = s["updates"]
        low = s["disk_free"] is not None and s["disk_free"] < 15
        sig = (u["count"], u["official"], u["aur"], (u["age"] or 0) // 60, tuple(s["failed"]),
               low, "check" in self._busy)
        if sig == self._sys_sig:
            return
        self._sys_sig = sig
        clear(self.sys_card)
        card = self.sys_card
        calm = not u["count"] and not s["failed"] and not low
        classes(card, on=["calm"] if calm else ["alert"], off=["alert"] if calm else ["calm"])
        top = P.hbox(10)
        if u["count"]:
            top.append(lbl(G["upd"], "sys-glyph upd", ellipsize=False))
            v = P.vbox(0)
            v.set_hexpand(True)
            v.append(lbl(f"{u['count']} update{'s' if u['count'] != 1 else ''}", "sys-head"))
            v.append(lbl(f"{u['official']} official · {u['aur']} AUR", "subtle sys-sub"))
            top.append(v)
        else:
            top.append(lbl(G["ok"], "sys-glyph ok", ellipsize=False))
            head = lbl("System up to date" if not s["failed"] and not low else "System", "sys-head")
            head.set_hexpand(True)
            top.append(head)
        chk = Gtk.Button(label=G["refresh"], css_classes=["small-btn", "icon"],
                         valign=Gtk.Align.CENTER)
        age = "" if u["age"] is None else \
            f"Checked {u['age'] // 60} min ago. " if u["age"] < 5400 else \
            f"Checked {u['age'] // 3600} h ago. "
        chk.set_tooltip_text(f"{age}Check for updates now")
        if "check" in self._busy:
            chk.set_child(Gtk.Spinner(spinning=True))
            chk.set_sensitive(False)
        chk.connect("clicked", lambda _b: self._check_updates())
        top.append(chk)
        if u["count"]:
            up = Gtk.Button(label="Update", css_classes=["small-btn", "accent"],
                            valign=Gtk.Align.CENTER)
            up.set_tooltip_text("Run the upgrade in a terminal")
            up.connect("clicked", lambda _b: self._launch([os.path.join(WB, "updates-run.sh")]))
            top.append(up)
        card.append(top)
        for scope, unit in s["failed"]:
            card.append(lbl(f"{G['warn']}  {unit} failed  ({scope})", "sys-line bad"))
        if low:
            card.append(lbl(f"{G['disk']}  Root disk {s['disk_free']}% free ({s['disk_avail']})",
                            "sys-line warn"))

    def _fill_notes(self, notes):
        sig = tuple(n["id"] for n in notes)
        self.n_title.set_text(f"NOTIFICATIONS  ·  {len(notes)}" if notes else "NOTIFICATIONS")
        self.clear_btn.set_sensitive(bool(notes))
        if sig == self._notes_sig:
            return
        self._notes_sig = sig
        clear(self.notes)
        if not notes:
            e = P.vbox(4, "notes-empty")
            e.set_vexpand(True)
            e.set_valign(Gtk.Align.CENTER)
            e.append(lbl(G["bell"], "empty-glyph", ellipsize=False, xalign=0.5))
            e.append(lbl("No notifications", "subtle", xalign=0.5))
            self.notes.append(e)
            return
        for n in notes:
            self.notes.append(self._note_row(n))

    def _note_row(self, n):
        row = Gtk.Box(css_classes=["note"])
        if n["urgency"] == "critical":
            row.add_css_class("critical")
        if n["live"]:
            row.add_css_class("live")
        v = P.vbox(2)
        v.set_hexpand(True)
        meta = P.hbox(6)
        meta.append(lbl(n["app"] or "Notification", "note-app"))
        if n["live"]:
            meta.append(lbl("on screen", "note-live", ellipsize=False))
        v.append(meta)
        v.append(lbl(n["summary"], "note-summary"))
        if n["body"]:
            v.append(lbl(n["body"], "note-body", lines=2))
        invocable = n["live"] and "default" in n["actions"]
        if invocable:
            row.add_css_class("clickable")      # only these glow on hover: they do something
            btn = Gtk.Button(css_classes=["note-main"], hexpand=True)
            btn.set_child(v)
            btn.set_tooltip_text(n["actions"]["default"])
            btn.connect("clicked", lambda _b, i=n["id"]: self._invoke(i))
            row.append(btn)
        else:
            row.append(v)
        x = Gtk.Button(label=G["x"], css_classes=["note-x"], valign=Gtk.Align.START)
        x.set_tooltip_text("Dismiss")
        x.connect("clicked", lambda _b, nn=n: self._dismiss_note(nn))
        row.append(x)
        return row

    # ---------------------------------------------------------------- in-place pages
    def _open_page(self, name):
        """Flip the CONTROLS column to `name`'s page; the rest of the card stays as it is."""
        if self._closing:
            return
        self._detach_page()
        if self.search.get_text():
            self.search.set_text("")             # back to the columns (a search hit opened it)
        self._page_seq += 1
        extra, focus = None, None
        title = EMBED[name][0] if name in EMBED else NATIVE_TITLE[name]
        try:
            if name in EMBED:
                _t, mod, cls = EMBED[name]
                import importlib
                obj = getattr(importlib.import_module(mod), cls)()
                body, extra = obj.embed(self.dismiss)
                self._page_obj = obj
            else:
                body = P.vbox(6, "qs-page-body")
                focus = getattr(self, f"_pg_{name}")(body)
        except Exception as exc:  # noqa: BLE001  (a broken page must not break the card)
            print(f"qs: page {name} failed:", repr(exc), file=sys.stderr)
            self._detach_page()
            body, extra, focus = P.vbox(6), None, None
            body.append(lbl(f"{title} couldn't open: {exc}", "error", lines=4))
        frame = self._page_frame(title, body, extra)
        old = self._page_w
        self._page, self._page_w = name, frame
        self.ctl.add_named(frame, f"page{self._page_seq}")
        self.ctl.set_visible_child(frame)
        if old is not None:
            P.after(PAGE_SLIDE_MS + 120, self._drop_page, old)
        if self.data and name in ("power", "awake"):
            self._mark_page(self.data)
        (focus or self._page_back).grab_focus()

    def _close_page(self):
        if self._page_w is None:
            return
        self._detach_page()
        old, self._page, self._page_w = self._page_w, None, None
        self.ctl.set_visible_child_name("tiles")
        P.after(PAGE_SLIDE_MS + 120, self._drop_page, old)
        self.search.grab_focus()
        self.refresh()                           # the tiles show what the page changed

    def _detach_page(self):
        if self._page_obj is not None:
            self._page_obj.detach()              # stops its probe; late reads are dropped
            self._page_obj = None
        if self._calc_timer:
            GLib.source_remove(self._calc_timer)
            self._calc_timer = 0

    def _drop_page(self, w):
        if w.get_parent() is self.ctl and w is not self._page_w:
            self.ctl.remove(w)

    def _page_frame(self, title, body, extra=None):
        """‹ TITLE ......... [switch]  over the page's content, which scrolls inside the column."""
        frame = P.vbox(8, "qs-page")
        nav = P.hbox(8, "qs-nav")
        back = Gtk.Button(label=G["back"], css_classes=["small-btn", "icon", "qs-back"],
                          valign=Gtk.Align.CENTER)
        back.set_tooltip_text("Back to the controls  (Esc)")
        back.connect("clicked", lambda _b: self._close_page())
        self._page_back = back
        nav.append(back)
        t = lbl(title.upper(), "qs-section")
        t.set_valign(Gtk.Align.CENTER)
        nav.append(t)
        if extra is not None:
            extra.set_valign(Gtk.Align.CENTER)
            nav.append(extra)
        frame.append(nav)
        sc = Gtk.ScrolledWindow(vexpand=True, css_classes=["qs-page-scroll"])
        sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sc.set_overlay_scrolling(False)          # an overlay scrollbar covers right-edge buttons
        body.set_margin_end(8)                   # clear of the scrollbar when there is one
        sc.set_child(body)
        frame.append(sc)
        return frame

    def _option(self, glyph, title, sub, fn):
        """One choice in a page: the audio-device row style (check · glyph · name / line)."""
        b = Gtk.Button(css_classes=["dev-row", "qs-opt"])
        h = P.hbox(8)
        b._check = lbl(" ", "dev-check", ellipsize=False)
        h.append(b._check)
        h.append(lbl(glyph, "res-glyph", ellipsize=False))
        v = P.vbox(0)
        v.set_valign(Gtk.Align.CENTER)
        v.append(lbl(title, "dev-name"))
        if sub:
            v.append(lbl(sub, "subtle res-sub"))
        h.append(v)
        b.set_child(h)
        b.connect("clicked", lambda _b: fn())
        return b

    @staticmethod
    def _set_current(b, on):
        b._check.set_text(G["ok"] if on else " ")
        classes(b, on=["current"] if on else [], off=[] if on else ["current"])

    def _mark_page(self, d):
        """Tick the choice that is live now (called on open and after every 3 s read). Not while
        its command runs: a read that started before the click would tick the old choice."""
        if self._page in self._busy:
            return
        if self._page == "power":
            for pid, b in self._opts.items():
                self._set_current(b, pid == d["power"])
        elif self._page == "awake":
            cur = "off" if not d["awake"] else ("on" if not d.get("awake_until") else None)
            for aid, b in self._opts.items():
                self._set_current(b, aid == cur)
            self._awake_line.set_text(awake_text(d) if d["awake"] else
                                      "Off: the screen locks and sleeps on idle")
            end = d.get("awake_until")
            self._awake_line.set_tooltip_text(
                time.strftime("Ends at %-I:%M %p", time.localtime(end)) if end else None)

    # -- power mode
    def _pg_power(self, body):
        self._opts = {}
        for pid, glyph, title, sub in POWER_INFO:
            b = self._option(glyph, title, sub, lambda p=pid: self._set_power(p))
            self._opts[pid] = b
            body.append(b)
        body.append(lbl("Settings › Power › Performance has turbo and CPU limits", "subtle res-sub"))

    def _set_power(self, pid):
        if self.data and self.data.get("power") == pid:
            return
        for p, b in self._opts.items():
            self._set_current(b, p == pid)       # answer the click now; the read confirms it
        self._do("power", ["powerprofilesctl", "set", pid])

    # -- keep awake
    def _pg_awake(self, body):
        self._awake_line = lbl("", "subtle", lines=2)
        body.append(self._awake_line)
        self._opts = {}
        for aid, glyph, title, sub in AWAKE_INFO:
            b = self._option(glyph, title, sub, lambda a=aid: self._set_awake(a))
            self._opts[aid] = b
            body.append(b)
        body.append(lbl("Closing the lid still suspends.", "subtle res-sub"))

    def _set_awake(self, aid):
        ka = os.path.join(SCRIPTS, "keep-awake.sh")
        argv = [ka, "off"] if aid == "off" else [ka, "on"] if aid == "on" else [ka, "on", aid]
        self._do("awake", argv, (13,))

    # -- screen layout
    def _pg_layout(self, body):
        self._layout_status = lbl("Reading the screens…", "subtle", lines=3)
        body.append(self._layout_status)
        self._layout_rows = []
        for prof, glyph, title, tail, needs_ext in LAYOUTS:
            # a profile change adds or removes screens, and this card could lose its own: start
            # it and close, as the old rofi menu did
            b = self._option(glyph, title, None,
                             lambda t=tail: self._launch([os.path.join(D.MONITORS, t[0])] + t[1:]))
            b._prof, b._needs_ext = prof, needs_ext
            self._layout_rows.append(b)
            body.append(b)
        body.append(lbl("FOCUSED SCREEN", "qs-section gap-top"))
        for glyph, title, sub, tail in TUNES:
            b = self._option(glyph, title, sub, lambda t=tail: self._tune_screen(t))
            body.append(b)
        self._read_layout()

    def _read_layout(self):
        seq = self._page_seq

        def worker():
            d = D.read_layout()
            P.idle(self._fill_layout, seq, d)
        threading.Thread(target=worker, daemon=True).start()

    def _fill_layout(self, seq, d):
        if seq != self._page_seq or self._closing:
            return
        cur = d["profile"]
        if cur:     # "Now: laptop · 1 active" + one line per screen
            now = f"Now: {cur}" + (f" · {d['count']}" if d["count"] else "")
            text = "\n".join([now] + [x.strip() for x in d["status"][1:]])
        else:
            text = "\n".join(x.strip() for x in d["status"]) or "Couldn't read the screens"
        self._layout_status.set_text(text)
        for b in self._layout_rows:
            b.set_sensitive(d["external"] or not b._needs_ext)
            b.set_tooltip_text(None if b.get_sensitive() else "No external screen connected")
            self._set_current(b, b._prof == cur)

    def _tune_screen(self, tail):
        run_clean([os.path.join(D.MONITORS, tail[0])] + tail[1:],
                  lambda _r: self._read_layout() if self._page == "layout" else None)

    # -- clipboard
    def _pg_clip(self, body):
        self._clip_filter = Gtk.Entry(placeholder_text="Filter the history…",
                                      css_classes=["qs-page-entry"])
        self._clip_filter.connect("changed", lambda _e: self._filter_clip())
        self._clip_filter.connect("activate", lambda _e: self._copy_first_clip())
        body.append(self._clip_filter)
        self._clip_list = P.vbox(2)
        self._clip_list.append(lbl("Reading the history…", "subtle"))
        body.append(self._clip_list)
        seq = self._page_seq

        def worker():
            rows = D.read_clipboard()
            P.idle(self._fill_clip, seq, rows)
        threading.Thread(target=worker, daemon=True).start()
        return self._clip_filter

    def _fill_clip(self, seq, rows):
        if seq != self._page_seq or self._closing:
            return
        clear(self._clip_list)
        if not rows:
            self._clip_list.append(lbl("The clipboard history is empty", "subtle"))
            return
        for raw, prev, img in rows:
            b = Gtk.Button(css_classes=["dev-row", "qs-opt"])
            h = P.hbox(8)
            h.append(lbl(G["image"] if img else G["text"], "res-glyph", ellipsize=False))
            h.append(lbl(prev or "(blank)", "dev-name"))
            b.set_child(h)
            b.set_tooltip_text(None if img else prev[:400])
            b._key = prev.lower()
            b.connect("clicked", lambda _b, r=raw: self._copy_clip(r))
            self._clip_list.append(b)
        self._filter_clip()

    def _filter_clip(self):
        q = self._clip_filter.get_text().strip().lower()
        for b in list(self._clip_list):
            if hasattr(b, "_key"):
                b.set_visible(q in b._key)

    def _copy_first_clip(self):
        for b in list(self._clip_list):
            if hasattr(b, "_key") and b.get_visible():
                b.emit("clicked")
                return

    def _copy_clip(self, raw):
        """cliphist decode → wl-copy, then close: the point is to paste it somewhere."""
        def decoded(r):
            if r is not None and r.returncode == 0 and r.stdout:
                copy_bytes(r.stdout, lambda _r: self.dismiss())
        run_clean(["cliphist", "decode"], decoded, data=(raw + "\n").encode(), timeout=5)

    # -- calculator
    def _pg_calc(self, body):
        self._calc_in = Gtk.Entry(placeholder_text="12*7 · 20% of 80 · 5 km to mi · 0x1F to dec",
                                  css_classes=["qs-page-entry"])
        self._calc_in.connect("changed", lambda _e: self._calc_later())
        self._calc_in.connect("activate", lambda _e: self._calc_copy())
        body.append(self._calc_in)
        self._calc_out = lbl("", "qs-calc-result", lines=3)
        self._calc_out.set_selectable(True)
        body.append(self._calc_out)
        self._calc_note = lbl("Enter copies the answer", "subtle res-sub")
        body.append(self._calc_note)
        body.append(lbl("THIS SESSION", "qs-section gap-top"))
        self._calc_hist = P.vbox(2)
        body.append(self._calc_hist)
        full = Gtk.Button(label="Open Qalculate!", css_classes=["small-btn"],
                          halign=Gtk.Align.START)
        full.connect("clicked", lambda _b: self._launch(["qalculate-gtk"]))
        body.append(full)
        self._calc_answer, self._calc_expr, self._calc_copy_wanted = "", "", False
        return self._calc_in

    def _calc_later(self):
        self._calc_copy_wanted = False           # typing on cancels an Enter still waiting
        if self._calc_timer:
            GLib.source_remove(self._calc_timer)
        self._calc_timer = GLib.timeout_add(150, self._calc_now)

    def _calc_now(self):
        self._calc_timer = 0
        expr, seq = self._calc_in.get_text(), self._page_seq

        def worker():
            ans = D.calc(expr)
            P.idle(self._calc_show, seq, expr, ans)
        threading.Thread(target=worker, daemon=True).start()
        return GLib.SOURCE_REMOVE

    def _calc_show(self, seq, expr, ans):
        if seq != self._page_seq or self._closing or expr != self._calc_in.get_text():
            return                               # typed on since: a newer answer is coming
        self._calc_answer, self._calc_expr = ans, expr
        self._calc_out.set_text(f"= {ans}" if ans else "")
        self._calc_note.set_text("Enter copies the answer")
        if self._calc_copy_wanted:
            self._calc_copy_wanted = False
            self._calc_copy()

    def _calc_copy(self):
        ans, expr = self._calc_answer, self._calc_in.get_text()
        if expr != self._calc_expr:
            # Enter inside the 150 ms wait, or before qalc answered: the answer on screen is
            # for older text. Work out this one now and copy when it lands.
            self._calc_copy_wanted = True
            if self._calc_timer:
                GLib.source_remove(self._calc_timer)
            self._calc_now()
            return
        if not ans:
            return
        expr = expr.strip()
        copy_bytes(ans.encode())
        self._calc_note.set_text(f"{G['ok']}  Copied {ans}")
        row = self._option(G["calc"], ans, expr, lambda a=ans: copy_bytes(a.encode()))
        row.set_tooltip_text("Copy this answer again")
        self._calc_hist.prepend(row)

    # ---------------------------------------------------------------- actions
    def _launch(self, argv):
        """Open something that is its own window / menu, then fade the card out. Start it first:
        dismiss() quits the main loop after 150 ms, so anything scheduled later never runs (and
        a rofi menu's exclusive keyboard grab wins over our on-demand one anyway)."""
        detached(argv)
        self.dismiss()

    def _launch_panel(self, name):
        # `launch` closes this panel itself (SIGTERM -> fade) and opens the other one
        detached([os.path.join(os.path.dirname(os.path.abspath(__file__)), "launch"), name])

    def _do(self, tid, argv, signals=()):
        """Run a toggle command off the main loop, mark the tile busy, then re-read."""
        if tid in self._busy:
            return
        self._busy.add(tid)
        if tid in self.tiles:
            self.tiles[tid].box.add_css_class("busy")

        def done(_r):
            self._busy.discard(tid)
            threading.Thread(target=waybar_signal, args=signals, daemon=True).start()
            self.refresh()
        P.run_async(argv, done, timeout=15)

    def _t_net(self):
        on = self.data and self.data["net"]["radio"]
        self._do("net", ["nmcli", "radio", "wifi", "off" if on else "on"])

    def _t_bt(self):
        on = self.data and self.data["bt"]["powered"]
        self._do("bt", ["bluetoothctl", "power", "off" if on else "on"], (18,))

    def _t_dnd(self):
        self._do("dnd", [os.path.join(WB, "dnd.sh"), "toggle"], (13,))

    def _t_night(self):
        self._do("night", [os.path.join(WB, "nightlight.sh"), "toggle"])

    def _t_awake(self):
        self._do("awake", [os.path.join(SCRIPTS, "keep-awake.sh"), "toggle"], (13,))

    def _t_power(self):
        cur = self.data and self.data["power"]
        if cur:
            self._do("power", ["powerprofilesctl", "set", POWER_NEXT.get(cur, "balanced")])

    def _t_game(self):
        self._do("game", [os.path.join(SCRIPTS, "game-mode.sh"), "toggle"], (13,))

    def _set_vol(self, v, final=True):
        run_latest("vol", ["wpctl", "set-volume", "-l", str(D.VOL_MAX), "@DEFAULT_AUDIO_SINK@",
                     f"{v / 100:.2f}"], (lambda _r: waybar_signal(10)) if final else None)

    def _set_mic(self, v, final=True):
        run_latest("mic", ["wpctl", "set-volume", "-l", str(D.VOL_MAX), "@DEFAULT_AUDIO_SOURCE@",
                     f"{v / 100:.2f}"], (lambda _r: waybar_signal(15)) if final else None)

    def _set_bright(self, v, final=True):
        # signal 17: the bar's brightness ICON (custom/nightlight) follows the level
        run_latest("bright", ["brightnessctl", "-q", "-d", "intel_backlight", "set", f"{v}%"],
                   (lambda _r: waybar_signal(17)) if final else None)

    def _mute_vol(self):
        self._do("vol", ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"], (10,))

    def _mute_mic(self):
        self._do("mic", ["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"], (15, 10))

    def _pick_sink(self, name):
        self._do("sink", ["pactl", "set-default-sink", name], (10,))

    def _pick_source(self, name):
        self._do("source", ["pactl", "set-default-source", name], (15,))

    def _media_cmd(self, cmd):
        P.run_async(["playerctl", cmd], lambda _r: self._media_tick())

    def _check_updates(self):
        self._busy.add("check")
        self._sys_sig = None
        if self.data:
            self._fill_system(self.data["system"])

        def done(_r):
            self._busy.discard("check")
            self._sys_sig = None
            threading.Thread(target=waybar_signal, args=(13,), daemon=True).start()
            self.refresh()
        P.run_async([os.path.join(WB, "updates.sh")], done, timeout=180)

    def _invoke(self, nid):
        P.run(["makoctl", "invoke", "-n", str(nid)], 3)     # before the loop quits
        self.dismiss()

    def _dismiss_note(self, n):
        if n["live"]:
            P.run(["makoctl", "dismiss", "-n", str(n["id"]), "--no-history"], 3)
        D.hide_notification(n["id"])
        threading.Thread(target=waybar_signal, args=(13,), daemon=True).start()
        self.refresh()

    def _clear_notes(self):
        newest = self.data["notes_newest"] if self.data else 0
        P.run(["makoctl", "dismiss", "--all", "--no-history"], 3)
        D.clear_notifications(newest)
        threading.Thread(target=waybar_signal, args=(13,), daemon=True).start()
        self.refresh()

    # ---------------------------------------------------------------- search
    def _app_list(self):
        if self._apps is None:
            apps = []
            for a in Gio.AppInfo.get_all():
                if not a.should_show():
                    continue
                kw = ""
                if isinstance(a, Gio.DesktopAppInfo):
                    kw = " ".join(a.get_keywords() or []) + " " + (a.get_generic_name() or "")
                apps.append((a.get_display_name() or a.get_name(), a.get_description() or "",
                             kw, a))
            apps.sort(key=lambda x: x[0].lower())
            self._apps = apps
        return self._apps

    def _search_changed(self, entry):
        q = entry.get_text().strip()
        if q and self.hover and not getattr(self, "pinned", True):
            self._pin()          # typing = using the card: don't close it when the pointer drifts
        if not q:
            self.stack.set_visible_child_name("main")
            self._hits = []
            return
        self.stack.set_visible_child_name("search")
        ok = D.matcher(q)
        controls = D.search_controls(q)[:9]
        settings = D.search_settings(q, limit=9)
        apps = [a for a in self._app_list() if ok(f"{a[0]} {a[2]}")]
        if len(apps) < 9:          # then descriptions, after the name matches
            apps += [a for a in self._app_list() if a not in apps and ok(a[1])]
        apps = apps[:9]
        self._hits = []
        for key in self.res_cols:
            clear(self.res_cols[key])
        for title, sub, _kw, act in controls:
            self._result("controls", G["control"], title, sub, lambda a=act: self._run_control(a))
        for h in settings:
            sub = h.page + (f" › {h.section.split(' › ')[-1]}" if h.section else "")
            self._result("settings", G["setting"], h.label, sub, lambda hh=h: self._open_setting(hh))
        for name, desc, _kw, info in apps:
            self._result("apps", G["app"], name, desc, lambda i=info: self._open_app(i),
                         gicon=info.get_icon())
        for key, lst in self.res_cols.items():
            if lst.get_first_child() is None:
                lst.append(lbl("No matches", "subtle no-match"))
        # Enter opens the first hit in reading order: controls, then settings, then apps
        order = {"controls": 0, "settings": 1, "apps": 2}
        self._hits.sort(key=lambda t: order[t[0]])

    def _result(self, col, glyph, title, sub, fn, gicon=None):
        b = Gtk.Button(css_classes=["result"])
        h = P.hbox(10)
        if gicon is not None:
            img = Gtk.Image.new_from_gicon(gicon)
            img.set_pixel_size(22)
            h.append(img)
        else:
            h.append(lbl(glyph, "res-glyph", ellipsize=False))
        v = P.vbox(0)
        v.append(lbl(title, "res-title"))
        if sub:
            v.append(lbl(sub, "subtle res-sub"))
        h.append(v)
        b.set_child(h)
        b.connect("clicked", lambda _b: fn())
        self.res_cols[col].append(b)
        self._hits.append((col, fn, b))

    def _open_hit(self, i):
        if 0 <= i < len(self._hits):
            self._hits[i][1]()

    def _run_control(self, act):
        if isinstance(act, str):
            if act.startswith("page:"):
                self._open_page(act[5:])         # clears the search itself
            elif act.startswith("tile:"):
                {"dnd": self._t_dnd, "night": self._t_night, "awake": self._t_awake,
                 "power": self._t_power, "game": self._t_game}[act[5:]]()
                self.search.set_text("")
            elif act == "check-updates":
                self.search.set_text("")
                self._check_updates()
            return
        if os.path.basename(act[0]) == "launch" and act[1] in EMBED:
            self._open_page(act[1])
        elif os.path.basename(act[0]) == "launch":
            self._launch_panel(act[1])
        else:
            self._launch(act)

    def _open_setting(self, h):
        argv = [os.path.join(CP, "controlpanel")]
        if h.setting_id:
            argv += ["--find", h.setting_id]
        else:
            argv += ["--page", h.page] + (["--view", h.view] if h.view else [])
        self._launch(argv)

    def _open_app(self, info):
        path = info.get_filename() if isinstance(info, Gio.DesktopAppInfo) else None
        if path:
            # through Hyprland, so the app gets the session's environment (no LD_PRELOAD) and
            # opens like any launcher start
            self._launch(["hyprctl", "dispatch", "exec", f"gio launch {shlex.quote(path)}"])
        else:
            try:
                info.launch([], None)
            except GLib.Error:
                pass
            self.dismiss()

    def _search_key(self, _c, keyval, _code, _state):
        if keyval == Gdk.KEY_Down and self._hits:
            self._hits[0][2].grab_focus()
            return True
        return False

    def _escape(self):
        """Esc steps back one level: the search, then an open page, then the card."""
        if self.search.get_text():
            self.search.set_text("")
            self.search.grab_focus()
        elif self._page_w is not None:
            self._close_page()
        else:
            self.dismiss()

    def _on_key(self, _c, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape:
            self._escape()
            return True
        return False


if __name__ == "__main__":
    QuickSettings().run()
