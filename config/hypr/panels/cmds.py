#!/usr/bin/env python3
"""Terminal command cheatsheet -- a searchable, read-only reference card.

Opened with SUPER+SHIFT+/ (SUPER+/ is the *keybind* sheet, keys.py). Same card,
same dismissal contract as every other panel: Escape, a click outside, or the
trigger again. It runs nothing and changes nothing -- the content is a static
table in cmds_data.py.

Layout: a search box that already has the keyboard when the card appears, a
category rail down the left that scrolls the list, and the commands themselves
in one scrolling column. Searching hides non-matching entries in place rather
than rebuilding the list, so filtering stays instant and the entry keeps focus.

Each command's detail lines (syntax / example / system / options / related) are
rendered as ONE Pango-markup label instead of a widget per line: 127 commands
is roughly 380 widgets this way and about 1500 the other, which is the
difference between a card that appears at once and one you wait for. The few
colours that markup needs are the same values style.css uses, listed once in
PALETTE below.
"""

import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])

import gi                                                        # noqa: E402

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib, Pango                  # noqa: E402

import cmds_data                                                 # noqa: E402
from _panel import Panel, hbox, vbox, label, after               # noqa: E402

CARD_W = 1240
NAV_W = 186
NAME_W = 214

# mirrors style.css -- Pango markup cannot take a CSS class, so the handful of
# colours used inside a detail label are spelled out here.
PALETTE = {
    "field":  "#6b7280",   # the "syntax" / "example" gutter word
    "value":  "#c3cad4",   # the command text itself
    "system": "#f5a623",   # marks the "on this machine" line
}

FIELDS = (                 # (key, gutter word)
    ("syntax",  "syntax"),
    ("example", "example"),
    ("system",  "system"),
    ("opts",    "options"),
    ("related", "related"),
)


def _esc(text):
    return GLib.markup_escape_text(text)


class Cmds(Panel):
    title = "Terminal Cheatsheet"
    width = CARD_W
    placement = "centre"

    def __init__(self):
        super().__init__()
        self._entries = []     # (widget, haystack) for every command row
        self._cats = []        # (heading, nav_button, [widgets], [haystacks])

    # runs on a worker thread -- a static table, no GTK, no I/O
    def load_data(self):
        return cmds_data.SECTIONS

    # -- build ----------------------------------------------------------
    def render(self, sections):
        self.card.add_css_class("cmds")

        self.search = Gtk.SearchEntry(
            placeholder_text="Search  —  rm · delete file · copy folder · network · git undo",
            hexpand=True,
        )
        self.search.add_css_class("cmds-search")
        self.search.connect("search-changed", self._on_search)
        # Escape clears a search first and only closes the card when it is empty;
        # capture phase, so this decides before GtkSearchEntry's own handling.
        esc = Gtk.EventControllerKey()
        esc.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        esc.connect("key-pressed", self._on_search_key)
        self.search.add_controller(esc)
        self.body.append(self.search)

        content = vbox(0, "cmds-list")
        content.set_hexpand(True)
        self._content = content

        nav = vbox(1, "cmds-nav")
        nav.set_size_request(NAV_W, -1)

        for name, items in sections:
            head = label(name.upper(), "cmds-cat")
            content.append(head)

            widgets, hays = [], []
            for entry in items:
                w = self._entry_widget(entry)
                content.append(w)
                widgets.append(w)
                hays.append(cmds_data.haystack(entry, name))

            btn = Gtk.Button(label=name, halign=Gtk.Align.FILL)
            btn.get_child().set_xalign(0.0)
            btn.add_css_class("cmds-nav-item")
            btn.connect("clicked", self._goto, head)
            nav.append(btn)

            self._cats.append({"head": head, "nav": btn,
                               "widgets": widgets, "hays": hays})
            self._entries.extend(zip(widgets, hays))

        self.scroller = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
            propagate_natural_height=True,
            max_content_height=self._max_height(),
            child=content,
        )
        self.scroller.add_css_class("cmds-scroll")
        self.scroller.set_hexpand(True)

        cols = hbox(14, "cmds-cols")
        cols.append(nav)
        cols.append(self.scroller)
        self.body.append(cols)

        self.foot = label("", "cmds-foot")
        self.body.append(self.foot)
        self._set_foot(len(self._entries))

        # the search box owns the keyboard the moment the card is up, so the
        # sheet is usable by typing without reaching for the mouse first
        after(20, self.search.grab_focus)

    def _entry_widget(self, entry):
        box = vbox(0, "cmds-entry")

        head = hbox(10, "cmds-head")
        name = label(entry["name"], "cmds-name")
        name.set_size_request(NAME_W, -1)
        name.set_wrap(False)
        name.set_ellipsize(Pango.EllipsizeMode.END)
        desc = label(entry["desc"], "cmds-desc")
        desc.set_hexpand(True)
        head.append(name)
        head.append(desc)
        box.append(head)

        lines = []
        for key, gutter in FIELDS:
            text = entry.get(key)
            if not text:
                continue
            colour = PALETTE["system"] if key == "system" else PALETTE["field"]
            lines.append(
                f'<span foreground="{colour}">{gutter:<8}</span>'
                f'<span foreground="{PALETTE["value"]}">{_esc(text)}</span>'
            )
        if lines:
            det = Gtk.Label(label="\n".join(lines), use_markup=True, xalign=0.0,
                            wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
            det.add_css_class("cmds-detail")
            box.append(det)

        if entry["warn"]:
            warn = label("⚠  " + entry["warn"], "cmds-warn")
            box.append(warn)

        return box

    # -- search ---------------------------------------------------------
    def _on_search(self, entry):
        query = entry.get_text()
        test = cmds_data.matcher(query)
        shown = 0

        for cat in self._cats:
            hits = 0
            for widget, hay in zip(cat["widgets"], cat["hays"]):
                match = test(hay)
                widget.set_visible(match)
                hits += match
            cat["head"].set_visible(hits > 0)
            # the rail stays put and dims instead of reflowing, so a category's
            # position does not move under the pointer while typing
            if hits:
                cat["nav"].remove_css_class("empty")
            else:
                cat["nav"].add_css_class("empty")
            shown += hits

        self._set_foot(shown, bool(query.strip()))
        self.scroller.get_vadjustment().set_value(0)

    def _on_search_key(self, _c, keyval, _code, _state):
        if keyval != Gdk.KEY_Escape:
            return False
        if self.search.get_text():
            self.search.set_text("")     # first Escape: clear the filter
            return True
        self.dismiss()                   # second Escape: close the card
        return True

    def _set_foot(self, shown, filtering=False):
        total = len(self._entries)
        if filtering:
            head = f"{shown} of {total} commands" if shown else "no match"
        else:
            head = f"{total} commands · {len(self._cats)} categories"
        self.foot.set_text(f"{head} · type to filter · Esc to clear, again to close")

    # -- navigation -----------------------------------------------------
    def _goto(self, _btn, heading):
        """Scroll the list so `heading` sits at the top of the viewport."""
        y = None
        try:
            ok, rect = heading.compute_bounds(self._content)
            if ok:
                y = rect.origin.y
        except Exception:  # noqa: BLE001
            pass
        if y is None:
            try:
                y = heading.get_allocation().y
            except Exception:  # noqa: BLE001
                return
        self.scroller.get_vadjustment().set_value(max(0, y))

    def _max_height(self):
        """Screen height less the bar, the search box and the card's chrome."""
        try:
            monitors = Gdk.Display.get_default().get_monitors()
            heights = [monitors.get_item(i).get_geometry().height
                       for i in range(monitors.get_n_items())]
            return max(300, min(heights) - 230) if heights else 720
        except Exception:  # noqa: BLE001
            return 720


if __name__ == "__main__":
    if "--dump" in sys.argv:                  # headless check, no GTK window
        for name, items in cmds_data.SECTIONS:
            print(f"== {name} ==")
            for e in items:
                print(f"  {e['name']:<24} {e['desc']}")
                if e["warn"]:
                    print(f"  {'':<24} ! {e['warn'][:70]}…")
    else:
        Cmds().run()
