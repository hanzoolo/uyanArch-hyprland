"""Quick Settings hover: where the Arch-logo capsule is, and where the pointer is (2026-12-10).

Shared by qs-hover (the watcher that opens the card when the pointer rests on the logo) and
_panel.Panel's hover mode (which closes the card when the pointer leaves the logo AND the card).
Standard library only, no GTK: the watcher runs all session long and must stay tiny.

Waybar has no hover command, so hover is found from outside it:

  * the capsule's position: waybar/scripts/bar-look.py writes its AT-REST offset from the bar's
    centre into ZONE_FILE on every apply (the pill is anchored on the clock), and load_zone()
    moves it to the logo's live position over AT-SPI (_LogoReader), because the right half hugs
    its content and the logo moves with it (2026-12-10, evening);
  * Waybar's layer surface (`hyprctl layers`) gives each monitor's bar: its edge (top / bottom),
    its height, and nothing while auto-hide has it hidden;
  * the pointer comes from Hyprland's IPC socket directly (`j/cursorpos`), with no process
    per poll.

Coordinates are Hyprland's global layout px throughout.
"""

import json
import os
import socket
import time

ZONE_FILE = os.path.expanduser("~/.local/state/waybar-look/qs-zone.json")
RUNTIME = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
PIN_FILE = os.path.join(RUNTIME, "hypr-panel-qs.pin")      # written by `launch qs` (a click)
STAMP_FILE = os.path.join(RUNTIME, "hypr-panel.last")      # `launch`'s debounce stamp
VPAD = 6          # px the hot zone reaches past the bar's surface (its 5 px layer margin)
VPAD_IN = 2       # ... and on the WINDOW side: windows sit only 5 px off the pill (2026-12-10)


def _sock_path():
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if not sig:
        return None
    return os.path.join(RUNTIME, "hypr", sig, ".socket.sock")


def ipc(cmd: str, timeout: float = 0.5):
    """One Hyprland IPC request (e.g. "j/cursorpos"); parsed JSON, or None."""
    path = _sock_path()
    if not path:
        return None
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(path)
            s.sendall(cmd.encode())
            chunks = []
            while True:
                b = s.recv(65536)
                if not b:
                    break
                chunks.append(b)
        return json.loads(b"".join(chunks) or b"null")
    except (OSError, ValueError):
        return None


def cursor():
    """(x, y) of the pointer, or None."""
    d = ipc("j/cursorpos")
    try:
        return float(d["x"]), float(d["y"])
    except (TypeError, KeyError, ValueError):
        return None


def layers(namespace: str, min_level: int = 0):
    """[(x, y, w, h)] of every mapped layer surface with this namespace, on layer level
    min_level or above (0 background, 1 bottom, 2 top, 3 overlay)."""
    d = ipc("j/layers") or {}
    out = []
    try:
        for mon in d.values():
            for lvl, lv in mon.get("levels", {}).items():
                if int(lvl) < min_level:
                    continue
                for ls in lv:
                    if ls.get("namespace") == namespace:
                        out.append((ls["x"], ls["y"], ls["w"], ls["h"]))
    except (AttributeError, KeyError, TypeError, ValueError):
        return []
    return out


def visible_bars():
    """Waybar's surfaces while they are SHOWN. Auto-hide (waybar/scripts/autohide.sh) doesn't
    unmap a hidden bar: Waybar drops it to the bottom level (1), so only level >= 2 counts."""
    return layers("waybar", 2)


def fullscreen_under(pt) -> bool:
    """A real fullscreen window (not a maximised one) on the workspace shown on the pointer's
    monitor: it covers the bar, so the logo there can't be hovered."""
    mons = ipc("j/monitors") or []
    ws = set()
    try:
        for m in mons:
            w, h = m["width"] / (m.get("scale") or 1), m["height"] / (m.get("scale") or 1)
            if m.get("transform", 0) % 2:
                w, h = h, w
            if m["x"] <= pt[0] < m["x"] + w and m["y"] <= pt[1] < m["y"] + h:
                ws.add(m["activeWorkspace"]["id"])
                if (m.get("specialWorkspace") or {}).get("id"):
                    ws.add(m["specialWorkspace"]["id"])
    except (KeyError, TypeError, ValueError):
        return False
    if not ws:
        return False
    try:
        return any(c.get("workspace", {}).get("id") in ws and (int(c.get("fullscreen", 0)) & 2)
                   for c in ipc("j/clients") or [])
    except (TypeError, ValueError, AttributeError):
        return False


QS_GLYPH = ""     # the logo label's text = its accessible name (bar-look.py QS_GLYPH)
ATSPI_TIMEOUT_MS = 250  # a hung Waybar must not stall the watcher
A11Y_RECHECK_S = 2.0    # A11yLink: a reader that can't find Waybar asks the bus at most this often


def a11y_registered(pids):
    """True if a process in `pids` has an app registered on the accessibility bus, False if
    not, None if the bus can't be asked. Asked over a NEW connection, so it doesn't depend on
    this process's libatspi link (A11yLink). One connection + 1 + n small calls."""
    try:
        from gi.repository import Gio, GLib
        sess = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        addr = sess.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress",
                              None, GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, 500,
                              None).unpack()[0]
        c = Gio.DBusConnection.new_for_address_sync(
            addr, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
            | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
    except Exception:                          # noqa: BLE001 (no gi, no bus, timeout)
        return None
    try:
        kids = c.call_sync("org.a11y.atspi.Registry", "/org/a11y/atspi/accessible/root",
                           "org.a11y.atspi.Accessible", "GetChildren", None,
                           GLib.VariantType("(a(so))"), Gio.DBusCallFlags.NONE, 500,
                           None).unpack()[0]
        for name, _path in kids:
            try:
                pid = c.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
                                  "org.freedesktop.DBus", "GetConnectionUnixProcessID",
                                  GLib.Variant("(s)", (name,)), GLib.VariantType("(u)"),
                                  Gio.DBusCallFlags.NONE, 500, None).unpack()[0]
            except Exception:                  # noqa: BLE001 (that client just left)
                continue
            if pid in pids:
                return True
        return False
    except Exception:                          # noqa: BLE001
        return None
    finally:
        try:
            c.close_sync(None)
        except Exception:                      # noqa: BLE001
            pass


class A11yLink:
    """Is this process's own libatspi link to the accessibility bus dead? (2026-12-13)

    When the bus overflows its per-user quota, its broker drops clients, and a long-running
    reader (pill-fill, qs-hover) can lose its link. It keeps reading the Waybar it already knew
    (apps are reached over a direct socket), but a restarted Waybar is never seen: libatspi
    doesn't reconnect, and Atspi.exit() + init() in the same process only raises. So when a
    reader can't find a running Waybar it calls lost(): if a fresh connection sees that Waybar
    registered, twice, A11Y_RECHECK_S apart, the link is dead and the caller should exit 1
    (systemd's Restart=on-failure brings it back with a new link). Once per program per Waybar
    pid (a marker in XDG_RUNTIME_DIR): a fresh process that still can't read Waybar (hung, not
    answering) must not restart in a loop."""

    def __init__(self, prog):
        self.prog, self.hits, self.next, self.key = prog, 0, 0.0, None
        self.marker = os.path.join(RUNTIME, f"{prog}.a11y-relink")

    def reset(self):
        self.hits = 0

    def lost(self, pids, now=None):
        now = time.monotonic() if now is None else now
        if not pids:
            return False
        key = ",".join(str(p) for p in sorted(pids))
        if key != self.key:                    # another Waybar: count from zero
            self.key, self.hits, self.next = key, 0, 0.0
        if now < self.next:
            return False
        self.next = now + A11Y_RECHECK_S
        if a11y_registered(set(pids)) is not True:
            self.hits = 0
            return False
        self.hits += 1
        if self.hits < 2:
            return False
        try:
            with open(self.marker, encoding="utf-8") as fh:
                if fh.read().strip() == key:
                    return False           # restarted for this Waybar already: don't loop
        except OSError:
            pass
        try:
            with open(self.marker, "w", encoding="utf-8") as fh:
                fh.write(key + "\n")
        except OSError:
            return False
        return True


class _LogoReader:
    """The Arch logo's live right edge, as an offset from the bar's centre, over AT-SPI (Waybar
    is GTK3; 2026-12-10, evening). The pill's right half hugs its content, so the logo moves
    with it (a headset battery appears, a mic alert shows); ZONE_FILE holds only bar-look.py's
    at-rest estimate. gi is imported on first use, the label is found once (a walk of ~30 D-Bus
    round trips) and kept; each read is then one extents call (~1 ms). The right half is the
    same on every bar (global data, the clock at each bar's centre), so any frame will do."""

    def __init__(self):
        self.A, self.labels = None, None
        self.link, self.relink, self.missing = None, False, None   # watch_a11y_link()

    def _atspi(self):
        if self.A is None:
            try:
                import gi
                gi.require_version("Atspi", "2.0")
                from gi.repository import Atspi
                try:
                    Atspi.set_timeout(ATSPI_TIMEOUT_MS, 2 * ATSPI_TIMEOUT_MS)
                except (AttributeError, TypeError):
                    pass
                self.A = Atspi
            except (ImportError, ValueError):
                self.A = False
        return self.A

    def _find(self, acc, depth):
        """The logo label under acc (depth levels at most), or None. Last child first: the logo
        ends the right half, and its label ends its module (a 220 ms walk became a few ms)."""
        if acc is None:
            return None
        if acc.get_name() == QS_GLYPH:
            return acc
        if depth:
            for i in reversed(range(acc.get_child_count())):
                hit = self._find(acc.get_child_at_index(i), depth - 1)
                if hit is not None:
                    return hit
        return None

    @staticmethod
    def _waybar_pids():
        pids = set()
        for d in os.listdir("/proc"):
            if d.isdigit():
                try:
                    with open(f"/proc/{d}/comm", encoding="utf-8") as fh:
                        if fh.read().strip() == "waybar":
                            pids.add(int(d))
                except OSError:
                    pass
        return pids

    def _walk(self):
        """[(zones box, logo label)] per bar frame: frame > zones box > [left, centre, right].
        Waybar's app is matched by PID, which the a11y bus daemon answers (0.1 ms): asking
        each app its name calls the app itself, and soffice took 227 ms (a restarted Waybar is
        listed after it), or a GTK4 card process would be asked by itself."""
        pids = self._waybar_pids()
        self.missing = pids or None          # cleared below once Waybar's app is found
        if not pids:
            return []
        d = self.A.get_desktop(0)
        out = []
        for i in range(d.get_child_count()):
            try:
                app = d.get_child_at_index(i)
                if app is None or app.get_process_id() not in pids:
                    continue
            except Exception:                  # noqa: BLE001 (a stale registration)
                continue
            self.missing = None
            for f in range(app.get_child_count()):
                box = app.get_child_at_index(f).get_child_at_index(0)
                # right zone > island-r > its box > sections (custom/qs) > box > label
                lab = self._find(box.get_child_at_index(box.get_child_count() - 1), 5)
                if lab is not None:
                    out.append((box, lab))
            break             # one Waybar
        return out

    def right_dx(self):
        """The logo capsule's right edge minus the bar's centre, in px, or None."""
        if not self._atspi():
            return None
        W = self.A.CoordType.WINDOW
        fresh = False
        for _attempt in (0, 1):
            try:
                if self.labels is None:
                    self.labels, fresh = self._walk(), True
                for box, lab in self.labels:
                    b, e = box.get_extents(W), lab.get_extents(W)
                    if b.width > 0 and e.width > 0 and e.x > -(1 << 30):
                        if self.link is not None:
                            self.link.reset()
                        return e.x + e.width - (b.x + b.width / 2)
            except Exception:                  # noqa: BLE001 (D-Bus error, timeout, no bus)
                pass
            self.labels = None                 # stale (Waybar restarted) or not found
            if fresh:                          # walked just now: no second walk this call
                break
        if self.link is not None:
            if self.missing:                   # Waybar runs, but isn't among our apps
                self.relink = self.relink or self.link.lost(self.missing)
            else:
                self.link.reset()
        return None


_reader = _LogoReader()


def watch_a11y_link(prog):
    """For a long-running caller (qs-hover): check A11yLink when Waybar can't be found; then
    a11y_relink_needed() says when to exit 1 and be restarted."""
    _reader.link = A11yLink(prog)


def a11y_relink_needed():
    return _reader.relink


def load_zone(live=True):
    """{"x": [dx0, dx1], "end": dx} -- offsets from the bar's centre -- or None (hover off: not
    the Pill look, Quick Settings not on the bar, or no file yet). live: shift bar-look.py's
    at-rest zone to where the logo really is (its right edge = x[1] - 3, the pill's end = that
    + the same distance as at rest); unreadable -> the at-rest zone."""
    try:
        with open(ZONE_FILE, encoding="utf-8") as fh:
            z = json.load(fh)
        if not z.get("x"):
            return None
    except (OSError, ValueError, AttributeError):
        return None
    if live:
        dx = _reader.right_dx()
        if dx is not None:
            d = round(dx - (z["x"][1] - 3))
            z = {**z, "x": [z["x"][0] + d, z["x"][1] + d], "end": z["end"] + d, "live": True}
    return z


def icon_rects(zone, bars):
    """[(x0, y0, x1, y1)] of the capsule on each bar: the hot zone."""
    if not zone:
        return []
    dx0, dx1 = zone["x"]
    # the full pad on the screen-edge side only: on the window side it reached into the window
    # above, whose corner could open the card (bar-look.py writes "edge", 2026-12-10)
    up, down = (VPAD_IN, VPAD) if zone.get("edge", "bottom") == "bottom" else (VPAD, VPAD_IN)
    out = []
    for bx, by, bw, bh in bars:
        cx = bx + bw / 2
        out.append((cx + dx0, by - up, cx + dx1, by + bh + down))
    return out


def inside(pt, rect) -> bool:
    return pt is not None and rect[0] <= pt[0] <= rect[2] and rect[1] <= pt[1] <= rect[3]


def last_launch_age_ms(now_ms: int):
    """How long ago `launch` last ran (any panel, click or hover), or None."""
    try:
        with open(STAMP_FILE, encoding="utf-8") as fh:
            return now_ms - int(fh.read().split()[0])
    except (OSError, ValueError, IndexError):
        return None
