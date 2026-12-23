"""Shared scaffolding for the Hyprland control panels.

A panel is a small GTK4 layer-shell surface anchored top-right under Waybar,
drawn as one "card". It owns no system state -- panels shell out to nmcli /
bluetoothctl.

Dismiss: click anywhere outside the card, or press Escape.
The panel is a one-shot process: it exits when closed.

The surface fills the screen but is fully transparent; a click-catcher box sits
*behind* the card (a sibling, via Gtk.Overlay) so clicks outside the card
dismiss, while clicks on the card reach its widgets untouched. There is no
focus-out dismiss (it fired while the pointer moved from the bar to the panel).

Responsiveness contract:
  * the window is shown immediately with a skeleton
  * `load_data()` runs on a worker thread -- NO GTK calls in it
  * `render(data)` runs on the main loop and (re)builds the body

NOTE: gtk4-layer-shell must be loaded before libwayland when used from Python.
The `launch` wrapper sets LD_PRELOAD=/usr/lib/libgtk4-layer-shell.so; running a
panel directly without it falls back to a normal floating window.
"""

import json
import os
import sys
import re
import signal
import subprocess
import threading

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib  # noqa: E402

try:
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell as LS
    _HAVE_LS = True
except (ValueError, ImportError):
    _HAVE_LS = False

CSS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "style.css")
# controlpanel/design.py (the active look's shape + accent) is importable from every panel
_CP = os.path.expanduser("~/.config/controlpanel")
if _CP not in sys.path:
    sys.path.append(_CP)


def derived_css(path, surface):
    """``path``'s stylesheet reshaped for the active look (corner radii + accent overlay) by
    ~/.config/controlpanel/design.py; the file as it is on Default, or if that module is missing."""
    with open(path, encoding="utf-8") as fh:
        css = fh.read()
    try:
        import design
        return design.derive(css, surface)
    except Exception:
        return css


WAYBAR_LOOK = os.path.expanduser("~/.config/waybar/look.jsonc")


def bar_height() -> int:
    """Waybar's height in px. Since 2026-12-09 it is a setting (Settings > Waybar), written by
    waybar/scripts/bar-look.py into look.jsonc (its `//` header lines are not JSON); a panel is
    one-shot, so reading it per launch is always current. 46 (the "Medium" size) if unreadable."""
    try:
        with open(WAYBAR_LOOK, encoding="utf-8") as fh:
            text = "".join(ln for ln in fh if not ln.lstrip().startswith("//"))
        d = json.loads(text)
        # the Pill look floats the window with layer margins: the bar occupies
        # height + margin from the screen edge (2026-12-09). Only the OUTER margin: the
        # window-side one is Settings > Waybar > Gap to windows (2026-12-10), not the bar
        outer = "margin-bottom" if bar_position() == "bottom" else "margin-top"
        return int(d.get("height", 46)) + int(d.get(outer, 0))
    except (OSError, ValueError, TypeError):
        return 46
CARD_WIDTH = 320
DEBUG = bool(os.environ.get("QS_DEBUG"))      # QS_DEBUG=1: log focus / pin / actions to stderr


def dbg(*a):
    if DEBUG:
        import time as _t
        print(f"[panel {_t.monotonic():.3f}]", *a, file=sys.stderr, flush=True)
WAYBAR_CONFIG = os.path.expanduser("~/.config/waybar/config.jsonc")


def bar_position() -> str:
    """"top" / "bottom" -- the edge Waybar is currently on.

    Waybar's own config is the state (waybar/scripts/bar-position.sh rewrites
    that one key when the bar is moved), and a panel is a one-shot process, so
    reading it at build time is always current. Anything unreadable or
    unexpected falls back to "top", the historical layout.
    """
    try:
        with open(WAYBAR_CONFIG, encoding="utf-8") as fh:
            m = re.search(r'"position"\s*:\s*"(top|bottom)"', fh.read())
        return m.group(1) if m else "top"
    except OSError:
        return "top"


def bar_margin(connector=None, edge=None) -> int:
    """Margin between a card and the screen edge Waybar is on, so the card sits 6 px off the bar.

    The card's surface has exclusive zone 0, so Hyprland already keeps it out of the space Waybar
    reserves (`reserved` in `hyprctl monitors`: 45 px for the Pill look = height + both layer
    margins). Adding the whole bar height on top of that counted the bar twice and left the card
    ~52 px above the pill (fixed 2026-12-10). So: the bar's height + 6, minus what is already
    reserved on that edge. An auto-hidden bar reserves 0 -> the full margin, clear of where it will
    appear. `connector` = the card's monitor (None: the focused one); unreadable -> the old value."""
    want = bar_height() + 6
    edge = edge or bar_position()
    try:
        import qs_zone as Z
        mons = Z.ipc("j/monitors") or []
        m = next((m for m in mons if m.get("name") == connector), None) if connector else None
        m = m or next((m for m in mons if m.get("focused")), None)
        if m is None:
            return want
        reserved = int(m["reserved"][1 if edge == "top" else 3])
    except (ImportError, KeyError, IndexError, TypeError, ValueError):
        return want
    return max(0, want - reserved)


# --------------------------------------------------------------------------- #
# subprocess helpers                                                          #
# --------------------------------------------------------------------------- #
def run(argv, timeout=8):
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        return subprocess.CompletedProcess(argv, 1, "", str(exc))


def out(argv, timeout=8):
    r = run(argv, timeout)
    return r.stdout.strip() if r.returncode == 0 else ""


def parallel(jobs, timeout=8):
    """Run several read commands concurrently (worker thread only).
    `jobs` maps a name to an argv; returns {name: stdout_str}."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(8, len(jobs) or 1)) as ex:
        futs = {k: ex.submit(out, v, timeout) for k, v in jobs.items()}
        return {k: f.result() for k, f in futs.items()}


def _once(cb, *args):
    """Wrap a callback for GLib.idle_add so its return value can't reschedule it."""
    cb(*args)
    return GLib.SOURCE_REMOVE


def idle(cb, *args):
    GLib.idle_add(_once, cb, *args)


def after(ms, cb, *args):
    GLib.timeout_add(ms, _once, cb, *args)


def run_async(argv, on_done=None, timeout=30):
    """Run a command off the UI thread; on_done(CompletedProcess) on the main loop."""
    def worker():
        r = run(argv, timeout)
        if on_done:
            idle(on_done, r)
    threading.Thread(target=worker, daemon=True).start()


def spawn(argv):
    """Launch a detached GUI app. Non-blocking, no shell, survives panel exit."""
    try:
        subprocess.Popen(argv, start_new_session=True,
                         stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------- #
# widget helpers                                                              #
# --------------------------------------------------------------------------- #
def label(text, css=None, xalign=0.0):
    lb = Gtk.Label(label=text)
    lb.set_xalign(xalign)
    lb.set_wrap(True)
    if css:
        for c in css.split():
            lb.add_css_class(c)
    return lb


def icon_button(glyph, tooltip=None, css="pill", on_click=None):
    b = Gtk.Button(label=glyph)
    for c in css.split():
        b.add_css_class(c)
    if tooltip:
        b.set_tooltip_text(tooltip)
    if on_click:
        b.connect("clicked", lambda _b: on_click())
    return b


def hbox(spacing=8, css=None):
    b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=spacing)
    if css:
        for c in css.split():
            b.add_css_class(c)
    return b


def vbox(spacing=6, css=None):
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    if css:
        for c in css.split():
            b.add_css_class(c)
    return b


def clickable_row(child, on_activate):
    """A .row that reacts to a plain click but still lets inner buttons work."""
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    row.add_css_class("row")
    child.set_hexpand(True)
    row.append(child)
    g = Gtk.GestureClick()
    g.set_button(1)
    # bubble phase: inner buttons handle their click first and stop propagation
    g.connect("released", lambda *_: on_activate())
    row.add_controller(g)
    row.set_cursor(Gdk.Cursor.new_from_name("pointer", None))
    return row


# --------------------------------------------------------------------------- #
# an on/off control that cannot drift from the system                         #
# --------------------------------------------------------------------------- #
TOGGLE_WATCHDOG_MS = 8000


class Toggle:
    """A Gtk.Switch that always shows what the *system* is really doing.

    Two GtkSwitch properties matter here and they are not the same thing:

      * ``active`` -- where the user last put the knob
      * ``state``  -- the state the backend has actually reached; this is what
                      sets the :checked CSS state, i.e. what the switch LOOKS
                      like

    A backend that is shelled out to (nmcli, bluetoothctl) cannot answer
    synchronously, so the ``state-set`` handler has to return True -- "I will
    report the real state myself later". That return value also suppresses
    GtkSwitch's *default* handler, which is the only thing that ever copies
    ``active`` into ``state``. Return True and then never write ``state``, and
    the switch freezes at whatever it looked like when the panel opened: Wi-Fi
    is on and the switch reads off, Wi-Fi is off and the switch reads on, and
    clicking it appears to do nothing.

    ``sync()`` is the other half of that contract: it is called from render()
    with the state just read back from the system and writes *both* properties,
    so they can never disagree.

    The widget is built once and lives in the panel header, never in the body
    that render() tears down, so no system state can remove it from the UI.
    """

    def __init__(self, on_request):
        """on_request(want_on, done) -- apply the change, call done() when settled."""
        self._on_request = on_request
        self._pending = False
        self.widget = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.widget.add_css_class("toggle")
        self._h = self.widget.connect("state-set", self._user_set)

    def sync(self, on, sensitive=True, tooltip=None):
        """Mirror the real system state. Safe to call from every render()."""
        if self._pending:
            return                       # a request is in flight; it wins
        self.widget.handler_block(self._h)
        self.widget.set_active(on)
        self.widget.set_state(on)        # the half GTK skipped -- keeps them equal
        self.widget.handler_unblock(self._h)
        self.widget.set_sensitive(sensitive)
        self.widget.set_tooltip_text(tooltip or ("On" if on else "Off"))

    def _user_set(self, _sw, want_on):
        if self._pending:
            return True
        self._pending = True
        self.widget.set_sensitive(False)
        # Watchdog: the control is re-armed even if the callback never arrives,
        # so a hung nmcli/bluetoothctl can never leave the toggle unusable.
        after(TOGGLE_WATCHDOG_MS, self.unlock)
        self._on_request(bool(want_on), self.unlock)
        return True                      # `state` is ours; sync() writes it

    def unlock(self, *_):
        if not self._pending:
            return
        self._pending = False
        self.widget.set_sensitive(True)


def section(text):
    """A small muted heading above a group of rows."""
    return label(text, "section")


# --------------------------------------------------------------------------- #
# the panel                                                                   #
# --------------------------------------------------------------------------- #
class Panel:
    """Subclass and implement load_data() (worker thread) + render(data) (main).

    Uses a bare Gtk.Window + GLib.MainLoop, not Gtk.Application -- the
    GApplication/D-Bus registration adds ~0.8-1.0 s to cold start, which is the
    whole budget for a control popover.
    """

    title = "Panel"
    width = CARD_WIDTH       # card width in px
    placement = "bar"        # "bar": against Waybar's edge, centred over the clicked bar icon
                             #        (right edge of the screen if not opened from the bar)
                             # "centre": centred on screen (for wide cards)
    poll_ms = 0              # >0: watch probe() and re-render when it changes
    hover = False            # opened by hovering Waybar's Arch logo (qs-hover): close when the
                             # pointer leaves the logo AND the card; a click pins it. See _hover_*.
    follow_cursor = False    # "bar" cards only: right-align the card with the pill's end (the
                             # Arch logo) instead of centring it on the icon. qs.py uses it;
                             # see _cursor_anchor().

    def __init__(self):
        self._closing = False
        self._probe_last = None
        self._polling = False
        self._loop = GLib.MainLoop()

    def run(self, *_):
        if self.hover and not self._hover_still_wanted():
            return        # the pointer only brushed the logo: don't flash a card 1-2 s later
        Gtk.init()
        self._build()
        self._loop.run()

    def _hover_still_wanted(self):
        """Hover mode, before any window exists (the cold start takes 1-2 s): open only if the
        pointer is still in the logo's column (within 80 px sideways: on the logo, or on its way
        up to where the card will be). Unknown pointer or zone -> open."""
        import qs_zone as Z
        pt = Z.cursor()
        rects = Z.icon_rects(Z.load_zone(), Z.visible_bars())
        if pt is None or not rects:
            return True
        return any(r[0] - 80 <= pt[0] <= r[2] + 80 for r in rects)

    # -- to override ------------------------------------------------------
    def load_data(self):
        """Runs on a worker thread. Return anything; passed to render(). No GTK."""
        return {}

    def render(self, data):
        """Runs on the main loop. Populate self.body from `data`."""
        self.body.append(label("empty panel"))

    def header_extra(self):
        """Optional widget at the right of the header (e.g. a Gtk.Switch)."""
        return None

    def target_monitor(self):
        """The Gdk.Monitor to pin the layer surface to, or None.

        None (the default) leaves the choice to the compositor, which puts the
        surface on whatever output it considers current -- fine for a panel
        anchored to a screen edge. A panel that has to line up with the Waybar
        module that opened it overrides this and names the output that module
        was clicked on, so placement never depends on where focus happens to be.
        """
        return None

    def probe(self):
        """Runs on a worker thread every `poll_ms`. No GTK.

        Return a cheap value that changes exactly when the panel has gone
        stale (a couple of terse status calls, not the full load_data()).
        When it differs from the last one the panel re-renders itself, so a
        change made outside the panel -- the link dropping, a device
        connecting, `nmcli radio wifi off` in a terminal -- shows up without
        reopening the panel. Return None to never auto-refresh.
        """
        return None

    def can_refresh(self):
        """False while an auto-refresh would destroy what the user is doing
        (a password form open, an entry focused). Manual refreshes ignore it."""
        return True

    # -- embedding (2026-12-12) -------------------------------------------
    def embed(self, host_dismiss):
        """Build this panel's content into a plain box for another card to host, with no window
        of its own: Quick Settings shows Wi-Fi / Bluetooth / Night light this way, inside its
        CONTROLS column. Returns (body, header_extra()). Polling runs as usual until detach().
        dismiss() (e.g. after "Advanced…" starts its editor) closes the host instead."""
        self._host_dismiss = host_dismiss
        self.body = vbox(10)
        self.body.append(label("Loading…", "subtle"))
        self.refresh()
        if self.poll_ms:
            GLib.timeout_add(self.poll_ms, self._poll)
        return self.body, self.header_extra()

    def detach(self):
        """The host stopped showing it: stop polling and drop reads still in flight."""
        self._closing = True

    # -- public --------------------------------------------------------
    def refresh(self, *_):
        """Reload data on a thread, then re-render."""
        def worker():
            try:
                data = self.load_data()
            except Exception as exc:  # noqa: BLE001
                data = {"_error": str(exc)}
            idle(self._apply, data)
        threading.Thread(target=worker, daemon=True).start()

    # -- internals ------------------------------------------------------
    def _build(self):
        win = Gtk.Window()
        self.win = win
        win.connect("close-request", self.dismiss)

        if _HAVE_LS:
            LS.init_for_window(win)
            LS.set_namespace(win, "hypr-panel")
            LS.set_layer(win, LS.Layer.OVERLAY)
            for edge in (LS.Edge.TOP, LS.Edge.BOTTOM, LS.Edge.LEFT, LS.Edge.RIGHT):
                LS.set_anchor(win, edge, True)
            # hover mode: no keyboard until pinned, so a card that opened under a passing
            # pointer never takes the keys from what you are typing in
            LS.set_keyboard_mode(win, LS.KeyboardMode.NONE if self.hover
                                 else LS.KeyboardMode.ON_DEMAND)
            mon = self.target_monitor()
            anchor = None
            if self.placement != "centre":
                if self.follow_cursor:
                    # Quick Settings: line the card up with the logo itself (the pill's right
                    # end), whether it was hovered or clicked, so where the pointer happened to
                    # be doesn't move the card; pointer + 24 if the logo can't be located
                    anchor = self._cursor_anchor("logo") or self._cursor_anchor("click")
                else:
                    # every other bar card (Wi-Fi, Bluetooth, ...): centred over the bar icon
                    # that was clicked; opened from anywhere else -> the screen's right edge
                    anchor = self._cursor_anchor("centre")
            if mon is None and anchor is not None:
                mon = anchor[0]
            if mon is not None:
                LS.set_monitor(win, mon)
        else:
            anchor = None

        self._load_css(Gdk.Display.get_default())

        card = vbox(10, "card")
        card.set_size_request(self.width, -1)
        self.card = card

        head = hbox(8)
        head.append(label(self.title, "title"))
        sp = Gtk.Box(hexpand=True)
        head.append(sp)
        self._head_slot = Gtk.Box()
        head.append(self._head_slot)
        extra = self.header_extra()
        if extra is not None:
            self._head_slot.append(extra)
        card.append(head)

        self.body = vbox(10)
        self.body.append(label("Loading…", "subtle"))
        card.append(self.body)

        revealer = Gtk.Revealer(
            transition_type=Gtk.RevealerTransitionType.CROSSFADE,
            transition_duration=110,
            child=card,
        )
        # a "bar" card hangs off whichever edge the bar is on; a "centre" card
        # sits in the middle of the screen but still clears the bar.
        pos = bar_position()
        bottom = pos == "bottom"
        conn = None
        if _HAVE_LS and mon is not None:
            try:
                conn = mon.get_connector()
            except (AttributeError, TypeError):
                conn = None
        gap = bar_margin(conn, pos)       # bar's side: 6 px off the bar, counted once
        if self.placement == "centre":
            revealer.set_halign(Gtk.Align.CENTER)
            revealer.set_valign(Gtk.Align.CENTER)
            revealer.set_margin_top(6 if bottom else gap)
            revealer.set_margin_bottom(gap if bottom else 6)
        else:
            revealer.set_halign(Gtk.Align.END)
            if bottom:
                revealer.set_valign(Gtk.Align.END)
                revealer.set_margin_top(6)
                revealer.set_margin_bottom(gap)
            else:
                revealer.set_valign(Gtk.Align.START)
                revealer.set_margin_top(gap)
                revealer.set_margin_bottom(6)
        revealer.set_margin_end(6)
        revealer.set_margin_start(6)
        if anchor is not None and self.placement != "centre":
            revealer.set_margin_end(anchor[1])

        # transparent click-catcher BEHIND the card (sibling, not ancestor):
        # clicks outside the card dismiss; clicks on the card are untouched.
        overlay = Gtk.Overlay()
        backdrop = Gtk.Box(hexpand=True, vexpand=True)
        backdrop.add_css_class("panel-root")
        overlay.set_child(backdrop)
        overlay.add_overlay(revealer)
        overlay.set_measure_overlay(revealer, False)
        win.set_child(overlay)

        self._revealer = revealer

        catch = Gtk.GestureClick()
        catch.set_button(0)
        catch.connect("released", lambda *_: self.dismiss())
        backdrop.add_controller(catch)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        win.add_controller(keys)

        # SIGTERM (sent by `launch` when another panel is opened) -> fade out too
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self.dismiss)

        if DEBUG:
            win.connect("notify::is-active", lambda w, _p: dbg("keyboard", "IN" if w.is_active() else "out"))
        win.present()
        revealer.set_reveal_child(True)
        self.refresh()
        if self.hover:
            self._hover_start()
        if self.poll_ms:
            GLib.timeout_add(self.poll_ms, self._poll)

    def _cursor_anchor(self, mode="click"):
        """(Gdk.Monitor, margin_end px) for the monitor under the pointer, clamped to keep the
        whole card on that screen; None if Hyprland can't be asked. Layout coordinates
        (hyprctl cursorpos) are logical px, so the monitor's width is divided by its scale.
          "click"  : the card's right edge ~24 px right of the pointer (the button's far side)
          "logo"   : right edge at the pill's right end (qs_zone) -- Quick Settings
          "centre" : the card centred on the pointer, ONLY while the pointer is on a shown
                     Waybar (a bar icon was clicked); None otherwise (keybind, drawer menu...)
        "logo" is None too if the zone or the bar under the pointer is unknown."""
        try:
            cur = json.loads(out(["hyprctl", "cursorpos", "-j"], 2) or "{}")
            mons = json.loads(out(["hyprctl", "monitors", "-j"], 2) or "[]")
            cx, cy = float(cur["x"]), float(cur["y"])
        except (ValueError, KeyError, TypeError):
            return None
        edge_x = cx + 24
        if mode in ("logo", "centre"):
            import qs_zone as Z
            # "centre" needs the pointer ON the bar; "logo" only its column (a hovered card
            # builds 1-2 s later, when the pointer may already be on its way up to it)
            bars = [b for b in Z.visible_bars() if b[0] <= cx < b[0] + b[2] and
                    (mode == "logo" or b[1] - 6 <= cy <= b[1] + b[3] + 6)]
            if not bars:
                return None
            if mode == "logo":
                zone = Z.load_zone()
                if not zone:
                    return None
                edge_x = bars[0][0] + bars[0][2] / 2 + zone["end"]
            else:
                edge_x = cx + self.width / 2
        for m in mons:
            sc = float(m.get("scale") or 1)
            w, h = m["width"] / sc, m["height"] / sc
            if m.get("transform", 0) % 2:
                w, h = h, w
            if m["x"] <= cx < m["x"] + w and m["y"] <= cy < m["y"] + h:
                gdk_mon = None
                mlist = Gdk.Display.get_default().get_monitors()
                for i in range(mlist.get_n_items()):
                    gm = mlist.get_item(i)
                    if gm.get_connector() == m["name"]:
                        gdk_mon = gm
                right = m["x"] + w - edge_x
                hi = max(6, w - self.width - 6)
                return gdk_mon, int(max(6, min(right, hi)))
        return None

    # -- hover mode (2026-12-10) -------------------------------------------
    # The card's surface does NOT cover Waybar (the bar's exclusive zone keeps it out), so the
    # card can't see the pointer once it is back on the bar. Instead, while the card is open
    # and not pinned, it asks Hyprland where the pointer is every HOVER_MS (IPC socket, no
    # process) and keeps itself open while the pointer is on the logo, on the card, or in the
    # strip between them. Out of all three for HOVER_GRACE_MS -> dismiss(). A click on the card
    # (pressing a tile, dragging a slider) or on the logo (`launch qs` -> the pin file) pins it:
    # it then stays until a click outside or Esc, like a clicked card.
    HOVER_MS = 90
    HOVER_GRACE_MS = 300

    def _hover_start(self):
        import qs_zone as Z
        self._Z = Z
        self.pinned = False
        self._out_since = None
        self._origin = None
        self._pressing = False
        self._kb = "none"             # the keyboard mode the surface has now
        self._kb_want = "none"        # the one it should have once no button is down
        zone = Z.load_zone()
        self._logo = Z.icon_rects(zone, Z.visible_bars())
        g = Gtk.GestureClick()
        g.set_button(0)
        g.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)   # observe; inner widgets still act
        g.connect("pressed", self._hover_pressed)
        self.card.add_controller(g)
        # the release is watched with a legacy controller, not this gesture: an inner widget that
        # claims the press (a slider's drag) cancels the gesture AT the press, so its "end" came
        # before the button was up (2026-12-10 review); raw events arrive whoever claims them
        rel = Gtk.EventControllerLegacy()
        rel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        rel.connect("event", self._hover_event)
        self.card.add_controller(rel)
        GLib.timeout_add(self.HOVER_MS, self._hover_tick)

    # Keyboard while hovered (2026-12-10). NONE while the pointer is only on the logo or the
    # strip (a passing pointer never takes your typing); EXCLUSIVE once it is ON the card, so
    # the search box takes typing straight away. ON_DEMAND alone was not enough: Hyprland hands
    # an on-demand layer the keyboard only on a later click, so a card pinned from the logo never
    # got it. Once pinned AND holding the keyboard, it steps down to ON_DEMAND (_pin_settle):
    # while any layer is EXCLUSIVE Hyprland refuses keyboard focus to every window ("Refusing a
    # keyboard focus to a window because of an exclusive ls"), so a pinned card would keep your
    # typing even after you click a window on the other screen. A mode change is a surface
    # commit that moves keyboard focus, so it is never applied while a button is down (it could
    # eat that click): it waits for the release.
    def _hover_pressed(self, *_):
        self._pressing = True
        dbg("press on card")
        self._pin()

    def _hover_event(self, c, _ev):
        ev = c.get_current_event()    # PyGObject passes the signal's own event as None
        if ev is not None and ev.get_event_type() == Gdk.EventType.BUTTON_RELEASE:
            self._pressing = False
            GLib.idle_add(self._kb_apply)
        return False                  # observe only

    def _kb_request(self, want):
        self._kb_want = want
        if not self._pressing:
            self._kb_apply()

    def _kb_apply(self):
        if self._closing or self._pressing or self._kb == self._kb_want:
            return False
        self._kb = self._kb_want
        dbg("keyboard mode ->", self._kb)
        if _HAVE_LS:
            LS.set_keyboard_mode(self.win, {"exclusive": LS.KeyboardMode.EXCLUSIVE,
                                            "on_demand": LS.KeyboardMode.ON_DEMAND}
                                 .get(self._kb, LS.KeyboardMode.NONE))
        return False

    def _pin_settle(self):
        """Pinned: once the card holds the keyboard, EXCLUSIVE -> ON_DEMAND (see above). Polled
        every 100 ms for up to 3 s; if it never gets the keyboard it stays EXCLUSIVE."""
        if self._closing:
            return GLib.SOURCE_REMOVE
        if self._kb == "exclusive" and not self._pressing and self.win.is_active():
            self._kb_request("on_demand")
            return GLib.SOURCE_REMOVE
        self._settle_n = getattr(self, "_settle_n", 0) + 1
        return GLib.SOURCE_CONTINUE if self._settle_n < 30 else GLib.SOURCE_REMOVE

    def _pin(self):
        if self.pinned:
            return
        self.pinned = True
        dbg("pinned")
        try:                          # tell `launch`: the next click on the logo closes it
            open(self._Z.PIN_FILE, "a").close()
        except OSError:
            pass
        self._kb_request("exclusive")
        GLib.timeout_add(100, self._pin_settle)

    def _card_rect(self):
        """The card in global layout px, or None before it is laid out."""
        if self._origin is None:
            panes = self._Z.layers("hypr-panel")
            if not panes:
                return None
            self._origin = panes[0][:2]
        ok, b = self.card.compute_bounds(self.win)
        if not ok or b.get_width() < 2:
            return None
        x0, y0 = self._origin[0] + b.get_x(), self._origin[1] + b.get_y()
        return (x0, y0, x0 + b.get_width(), y0 + b.get_height())

    def _hover_keep(self, pt, card):
        """True while the pointer is on the logo, the card, or the strip joining them."""
        Z = self._Z
        if any(Z.inside(pt, r) for r in self._logo):
            return True
        if card is None:
            return False
        if Z.inside(pt, card):
            return True
        for lg in self._logo:
            bridge = (lg[0] - 30, min(card[1], lg[1]), max(card[2], lg[2]), max(card[3], lg[3]))
            if card[0] - 1 <= lg[2] and Z.inside(pt, bridge):
                return True
        return False

    def _hover_tick(self):
        if self._closing or self.pinned:
            return GLib.SOURCE_REMOVE
        if os.path.exists(self._Z.PIN_FILE):
            self._pin()
            return GLib.SOURCE_REMOVE
        pt = self._Z.cursor()
        card = self._card_rect()
        # the logo moves with the pill's right half (it hugs its content: Wi-Fi %, a headset
        # battery, the mic alert), so re-read it about once a second (cached AT-SPI, ~1 ms)
        now_ms = GLib.get_monotonic_time() // 1000
        if now_ms - getattr(self, "_logo_at", 0) >= 1000:
            self._logo_at = now_ms
            self._logo = self._Z.icon_rects(self._Z.load_zone(), self._Z.visible_bars()) \
                or self._logo
        if pt is not None and card is not None:
            self._kb_request("exclusive" if self._Z.inside(pt, card) else "none")
        if pt is None or self._hover_keep(pt, card):
            self._out_since = None
        else:
            now = GLib.get_monotonic_time() // 1000
            if self._out_since is None:
                self._out_since = now
            elif now - self._out_since >= self.HOVER_GRACE_MS:
                self.dismiss()
                return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def _poll(self):
        if self._closing:
            return GLib.SOURCE_REMOVE
        if not self._polling and self.can_refresh():
            self._polling = True

            def worker():
                try:
                    p = self.probe()
                except Exception:  # noqa: BLE001
                    p = None
                idle(self._probed, p)
            threading.Thread(target=worker, daemon=True).start()
        return GLib.SOURCE_CONTINUE

    def _probed(self, p):
        self._polling = False
        if p is not None and p != self._probe_last and not self._closing:
            self._probe_last = p
            self.refresh()

    def _apply(self, data):
        if self._closing:                       # detached (embedded) or fading out
            return False
        if isinstance(data, dict) and "_probe" in data:
            self._probe_last = data["_probe"]
        for c in list(self.body):
            self.body.remove(c)
        if isinstance(data, dict) and data.get("_error"):
            self.body.append(label(data["_error"], "error"))
            return False
        try:
            self.render(data)
        except Exception as exc:  # noqa: BLE001
            self.body.append(label(str(exc), "error"))
        return False

    def _on_key(self, _c, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape:
            self.dismiss()
            return True
        return False

    def dismiss(self, *_):
        host = getattr(self, "_host_dismiss", None)
        if host is not None:                    # embedded: closing means closing the host card
            self._closing = True
            host()
            return True
        if self._closing:
            return True
        self._closing = True
        rev = getattr(self, "_revealer", None)
        if rev is not None:
            rev.set_reveal_child(False)          # fade the card out (~110 ms)
            after(150, self._loop.quit)
        else:
            self._loop.quit()
        return True

    def _load_css(self, display):
        prov = Gtk.CssProvider()
        try:
            prov.load_from_string(derived_css(CSS_PATH, "panel"))
            Gtk.StyleContext.add_provider_for_display(
                display, prov, Gtk.STYLE_PROVIDER_PRIORITY_USER
            )
        except (GLib.Error, OSError):
            pass
