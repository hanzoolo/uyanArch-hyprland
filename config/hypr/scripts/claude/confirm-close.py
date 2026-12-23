#!/usr/bin/env python3
"""SUPER+Q / Ctrl+Z confirm: a "spotlight" over THE window being closed (any app) or paused (Claude).

A full-monitor GTK4 layer-shell overlay (namespace `claude-confirm`) dims and
blurs everything except the window being closed. That window stays sharp,
outlined in Claude orange, and a glass card in the terminal's own style sits
centred on it. With two Claude terminals side by side it's clear which one
SUPER+Q is about to close.

    confirm-close.py --address 0x… [--mode close|pause|app] [--name App] [--session "detail line"]…
        exit 0 = close it (pause it), 1 = keep (also on any error -> safe side)
    --test             no keyboard grab, auto "keep" after 1.5 s (live check)
    --preview OUT.png  render offscreen instead (run under Xvfb; --backdrop IMG
                       paints a screenshot behind it, since there's no compositor)

Keys: Enter = go ahead (Close it / Pause it, which has the focus), Escape = Keep open.
Clicking anywhere outside the card = Keep open. Whether a window asks at all is set in
Settings › Closing windows (close-window reads ~/.config/hypr/close-rules.json).
Look: background, alpha, foreground, font and red come from ~/.config/foot/foot.ini
at runtime (theme-managed by controlpanel/themes.py), so it follows the terminal.
Blur: `layerrule = match:namespace ^claude-confirm$, blur on` + `ignore_alpha 0.3`
in hyprland.conf. The cut-out (alpha 0) stays sharp, while the veil and card blur.
Called by close-window (SUPER+Q) and ctrl-z (Ctrl+Z, --mode pause).
Docs: arch-linux docs/dev-environment.md › Claude Code: SUPER+Q and Ctrl+Z confirms.
"""
import argparse
import json
import math
import os
import subprocess
import sys

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

CLAUDE_ORANGE = "#D97757"     # Claude's own accent: outline + card border
VEIL_ALPHA = 0.45             # > ignore_alpha (0.3), so the veil gets blurred
ROUNDING = 11                 # Hyprland `rounding` (variables.conf)
KEEP, CLOSE = 1, 0             # CLOSE = "go ahead" (close, or pause in --mode pause)

# --mode close: SUPER+Q over Claude. --mode app: SUPER+Q over any other window
# (--name fills the title). --mode pause: Ctrl+Z over Claude (ctrl-z).
TEXT = {
    "close": {"title": "Close this Claude Code window?", "mark": "✻",
              "default_session": "Claude Code session",
              "note": "Closing this window ends the session. Reopen it later "
                      "with claude --resume.",
              "go": "Close it", "keep": "Keep open", "hint": "Enter = close · Esc = keep"},
    "pause": {"title": "Pause Claude Code?", "mark": "✻",
              "default_session": "Claude Code session",
              "note": "Ctrl+Z pauses (suspends) Claude and drops you to the shell. "
                      "Type fg there to bring it back.",
              "go": "Pause it", "keep": "Keep working", "hint": "Enter = pause · Esc = keep"},
    "app": {"title": "Close this window?", "mark": "✕", "default_session": None,
            "note": "Anything unsaved in it may be lost.",
            "go": "Close it", "keep": "Keep open", "hint": "Enter = close · Esc = keep"},
}


def foot_look():
    """bg/fg/alpha/red/font from foot.ini; sane defaults if anything is missing."""
    look = {"background": "000000", "foreground": "ffffff", "alpha": 0.75,
            "regular1": "ef4444", "font": "JetBrainsMono Nerd Font"}
    sections, cur = {}, "main"
    try:
        with open(os.path.expanduser("~/.config/foot/foot.ini"), encoding="utf-8") as fh:
            for raw in fh:
                line = raw.split("#", 1)[0].strip() if not raw.lstrip().startswith("#") else ""
                if not line:
                    continue
                if line.startswith("[") and line.endswith("]"):
                    cur = line[1:-1].strip()
                    continue
                if "=" in line:
                    k, v = (s.strip() for s in line.split("=", 1))
                    sections.setdefault(cur, {})[k] = v
    except OSError:
        return look
    colors = sections.get("colors-dark") or sections.get("colors") or {}
    for k in ("background", "foreground", "regular1"):
        if len(colors.get(k, "")) == 6:
            look[k] = colors[k]
    try:
        look["alpha"] = float(colors.get("alpha", look["alpha"]))
    except ValueError:
        pass
    font = sections.get("main", {}).get("font", "")
    if font:
        look["font"] = font.split(":", 1)[0].split(",", 1)[0].strip()
    return look


def rgba(hex6, a):
    r, g, b = (int(hex6[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{a})"


def css(look):
    return f"""
window, window.background {{ background: transparent; }}
.card {{
  background: {rgba(look['background'], min(1.0, look['alpha'] + 0.1))};
  color: #{look['foreground']};
  border: 1px solid alpha({CLAUDE_ORANGE}, 0.85);
  border-radius: {ROUNDING + 3}px;
  padding: 22px 24px 18px 24px;
  font-family: "{look['font']}";
  box-shadow: 0 10px 40px rgba(0,0,0,0.55);
}}
.title {{ font-size: 15pt; font-weight: bold; }}
.mark {{ color: {CLAUDE_ORANGE}; font-size: 15pt; font-weight: bold; }}
.session {{ font-size: 10.5pt; color: {CLAUDE_ORANGE}; }}
.note {{ font-size: 9.5pt; color: alpha(#{look['foreground']}, 0.72); }}
.hint {{ font-size: 8.5pt; color: alpha(#{look['foreground']}, 0.5); }}
button {{
  font-family: "{look['font']}"; font-size: 10.5pt;
  padding: 7px 18px; border-radius: {ROUNDING - 3}px;
  background: alpha(#{look['foreground']}, 0.08);
  color: #{look['foreground']};
  border: 1px solid alpha(#{look['foreground']}, 0.18);
  box-shadow: none;
}}
button:hover {{ background: alpha(#{look['foreground']}, 0.15); }}
button:focus-visible, button:focus {{ outline: 2px solid {CLAUDE_ORANGE}; outline-offset: 1px; }}
button.danger {{
  color: #{look['regular1']};
  background: alpha(#{look['regular1']}, 0.12);
  border-color: alpha(#{look['regular1']}, 0.45);
}}
button.danger:hover {{ background: alpha(#{look['regular1']}, 0.24); }}
button.default {{ border-color: alpha({CLAUDE_ORANGE}, 0.7); }}
"""


def geometry(address):
    """(monitor_name, monitor_rect, window_rect) in logical coordinates, or None."""
    def j(*a):
        return json.loads(subprocess.run(["hyprctl", "-j", *a], capture_output=True,
                                         text=True, check=False).stdout or "[]")
    win = next((c for c in j("clients") if c.get("address") == address), None)
    if not win:
        return None
    mon = next((m for m in j("monitors") if m.get("id") == win.get("monitor")), None)
    if not mon:
        return None
    scale = mon.get("scale") or 1
    mrect = (mon["x"], mon["y"], round(mon["width"] / scale), round(mon["height"] / scale))
    (wx, wy), (ww, wh) = win["at"], win["size"]
    return mon["name"], mrect, (wx - mon["x"], wy - mon["y"], ww, wh)


def rounded(cr, x, y, w, h, r):
    r = max(0, min(r, w / 2, h / 2))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def build(win, mrect, wrect, sessions, look, backdrop, done, text):
    _, _, mw, mh = mrect
    x, y, w, h = wrect
    overlay = Gtk.Overlay()
    overlay.set_size_request(mw, mh)

    veil = Gtk.DrawingArea()
    veil.set_hexpand(True)
    veil.set_vexpand(True)
    oc = Gdk.RGBA()
    oc.parse(CLAUDE_ORANGE)
    bg_pix = None
    if backdrop:
        from gi.repository import GdkPixbuf
        bg_pix = GdkPixbuf.Pixbuf.new_from_file(backdrop)

    def draw(_area, cr, _w, _h):
        if bg_pix is not None:                       # preview only: fake desktop behind
            Gdk.cairo_set_source_pixbuf(cr, bg_pix, 0, 0)
            cr.paint()
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)  # screen minus the window = veil
        cr.rectangle(0, 0, mw, mh)
        rounded(cr, x, y, w, h, ROUNDING)
        cr.set_source_rgba(0, 0, 0, VEIL_ALPHA)
        cr.fill()
        rounded(cr, x - 1.5, y - 1.5, w + 3, h + 3, ROUNDING + 1.5)   # orange outline
        cr.set_source_rgba(oc.red, oc.green, oc.blue, 0.95)
        cr.set_line_width(3)
        cr.stroke()

    veil.set_draw_func(draw)
    click = Gtk.GestureClick()
    click.connect("released", lambda *_: done(KEEP))
    veil.add_controller(click)
    overlay.set_child(veil)

    # A box exactly over the target window, with the card centred in it.
    spot = Gtk.Box()
    spot.set_halign(Gtk.Align.START)
    spot.set_valign(Gtk.Align.START)
    spot.set_margin_start(max(0, x))
    spot.set_margin_top(max(0, y))
    spot.set_size_request(w, h)

    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    card.add_css_class("card")
    card.set_halign(Gtk.Align.CENTER)
    card.set_valign(Gtk.Align.CENTER)
    card.set_hexpand(True)
    card.set_size_request(min(470, max(300, w - 48)), -1)

    head = Gtk.Box(spacing=10)
    mark = Gtk.Label(label=text["mark"])
    mark.add_css_class("mark")
    title = Gtk.Label(label=text["title"], xalign=0)
    title.add_css_class("title")
    title.set_wrap(True)
    head.append(mark)
    head.append(title)
    card.append(head)

    width_chars = max(28, min(46, (w - 96) // 10))   # keeps the card ~470 px or narrower
    title.set_max_width_chars(width_chars)
    default = [text["default_session"]] if text["default_session"] else []
    for s in sessions or default:
        lab = Gtk.Label(label=f"▸ {s}", xalign=0)
        lab.add_css_class("session")
        lab.set_ellipsize(3)  # END
        lab.set_max_width_chars(width_chars)
        card.append(lab)

    note = Gtk.Label(label=text["note"], xalign=0)
    note.add_css_class("note")
    note.set_wrap(True)
    note.set_max_width_chars(width_chars)
    note.set_margin_top(4)
    card.append(note)

    row = Gtk.Box(spacing=10)
    row.set_margin_top(10)
    hint = Gtk.Label(label=text["hint"], xalign=0)
    hint.add_css_class("hint")
    hint.set_hexpand(True)
    row.append(hint)
    close_b = Gtk.Button(label=text["go"])
    close_b.add_css_class("danger")
    close_b.add_css_class("default")         # Enter does this (focused + orange border)
    close_b.connect("clicked", lambda *_: done(CLOSE))
    keep_b = Gtk.Button(label=text["keep"])
    keep_b.connect("clicked", lambda *_: done(KEEP))
    row.append(close_b)
    row.append(keep_b)
    card.append(row)

    spot.append(card)

    def on_spot_click(gesture, _n, px, py):
        # A click on the bare window area (not on the card) = keep open.
        if gesture.get_widget().pick(px, py, Gtk.PickFlags.DEFAULT) is spot:
            done(KEEP)
    spot_click = Gtk.GestureClick()
    spot_click.connect("released", on_spot_click)
    spot.add_controller(spot_click)
    overlay.add_overlay(spot)

    def on_key(_c, kv, *_):
        # Enter goes ahead (the focus starts there), unless Tab/arrows moved it to Keep.
        if kv in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
            done(KEEP if win.get_focus() is keep_b else CLOSE)
            return True
        if kv == Gdk.KEY_Escape:
            done(KEEP)
            return True
        return False
    keys = Gtk.EventControllerKey()
    keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)   # before the focused button
    keys.connect("key-pressed", on_key)
    win.add_controller(keys)
    win.set_child(overlay)
    return close_b


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--address", required=True)
    ap.add_argument("--session", action="append", default=[])
    ap.add_argument("--mode", choices=sorted(TEXT), default="close")
    ap.add_argument("--name", help="--mode app: the app's name, for the title")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--preview")
    ap.add_argument("--backdrop")
    a = ap.parse_args()

    text = dict(TEXT[a.mode])
    if a.mode == "app" and a.name:
        text["title"] = f"Close {a.name}?"
    geo = geometry(a.address)
    if not geo:
        print("confirm-close: window not found", file=sys.stderr)
        return KEEP
    mon_name, mrect, wrect = geo
    look = foot_look()
    result = {"code": KEEP}

    settings = Gtk.Settings.get_default()
    if settings:
        settings.set_property("gtk-enable-animations", False)
    prov = Gtk.CssProvider()
    prov.load_from_string(css(look))
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                              Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    loop = GLib.MainLoop()
    win = Gtk.Window(title=text["title"])
    win.set_decorated(False)

    def done(code):
        result["code"] = code
        win.set_visible(False)
        loop.quit()

    if not a.preview:
        gi.require_version("Gtk4LayerShell", "1.0")
        from gi.repository import Gtk4LayerShell as LS
        if not LS.is_supported():
            raise RuntimeError("layer-shell not supported (missing LD_PRELOAD?)")
        LS.init_for_window(win)
        LS.set_namespace(win, "claude-confirm")
        LS.set_layer(win, LS.Layer.OVERLAY)
        for edge in (LS.Edge.TOP, LS.Edge.BOTTOM, LS.Edge.LEFT, LS.Edge.RIGHT):
            LS.set_anchor(win, edge, True)
        LS.set_exclusive_zone(win, -1)
        LS.set_keyboard_mode(win, LS.KeyboardMode.NONE if a.test
                             else LS.KeyboardMode.EXCLUSIVE)
        for m in Gdk.Display.get_default().get_monitors():
            if m.get_connector() == mon_name:
                LS.set_monitor(win, m)
                break
    else:
        win.set_default_size(mrect[2], mrect[3])

    go_b = build(win, mrect, wrect, a.session, look, a.backdrop, done, text)
    win.connect("close-request", lambda *_: (done(KEEP), True)[1])
    win.present()
    go_b.grab_focus()

    if a.test:
        GLib.timeout_add(1500, lambda: done(KEEP))
    if a.preview:
        def snap():
            child = win.get_child()
            paintable = Gtk.WidgetPaintable.new(child)
            sn = Gtk.Snapshot()
            paintable.snapshot(sn, mrect[2], mrect[3])
            node = sn.to_node()
            if node is None:
                return True                       # no frame yet, try again
            win.get_renderer().render_texture(node, None).save_to_png(a.preview)
            done(KEEP)
            return False
        GLib.timeout_add(600, snap)
    loop.run()
    return result["code"]


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:              # never close a session because of a bug here
        print(f"confirm-close: {exc}", file=sys.stderr)
        sys.exit(2)
