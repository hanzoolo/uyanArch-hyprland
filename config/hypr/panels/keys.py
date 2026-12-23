#!/usr/bin/env python3
"""Hyprland keybind cheatsheet -- a read-only reference card.

Opened from the Waybar Drawer ("Keybinds") or with SUPER+/; Escape, a click
outside the card, or pressing either trigger again closes it. It changes
nothing: every row is read from ~/.config/hypr/conf.d/keybinds.conf at open
time by hyprkeys.py, so the sheet cannot drift from the real configuration.

A search box has the keyboard when the card opens. Typing only *highlights*: every
row stays where it is, matching rows light up (and the matched letters inside them),
the rest dim. Enter / Shift+Enter step through the hits, Esc clears then closes.
Space or "+" separates words, all of which must match ("super shift" or "super+b").

Wider and centred rather than pinned under the bar like the wifi/bt panels --
`width` / `placement` on the Panel base. Two balanced columns of categories,
inside a scroller that only engages if the sheet is taller than the screen.
"""

import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])

import gi                                                        # noqa: E402

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib                         # noqa: E402

import hyprkeys                                                  # noqa: E402
from _panel import Panel, hbox, vbox, label, after               # noqa: E402

# Search hits: the active look's accent (controlpanel/design.py); Default's amber on its ground.
try:
    import design                                                 # noqa: E402  (path set by _panel)
    HIT_BG, HIT_FG = design.accent_hex("#f5a623"), design.on_accent_hex("#121212")
except Exception:
    HIT_BG, HIT_FG = "#f5a623", "#121212"

CARD_W = 1180
COMBO_W = 185          # key-combo column; fits "Super + Shift + Backspace"
DESC_W = 340           # wide enough that no current description wraps


def _split(sections):
    """Deal the categories into two columns of roughly equal height.

    Weight = rows + 2 for the category heading. Categories are kept whole and
    in order, so the sheet still reads top-to-bottom, left-to-right.
    """
    weights = [len(items) + 2 for _, items in sections]
    half = sum(weights) / 2
    cut, acc = len(sections), 0
    for i, w in enumerate(weights):
        # stop where the running total is closest to half
        if acc + w > half:
            cut = i if abs(acc - half) <= abs(acc + w - half) else i + 1
            break
        acc += w
    cut = min(max(cut, 1), len(sections) - 1) if len(sections) > 1 else 1
    return sections[:cut], sections[cut:]


class Keys(Panel):
    title = "Keybinds"
    width = CARD_W
    placement = "centre"

    # runs on a worker thread -- plain file parsing, no GTK
    def load_data(self):
        return hyprkeys.ordered_sections()

    def render(self, sections):
        self.card.add_css_class("keys")
        self._rows = []          # [{row, combo, desc, hay, ctext, dtext}]
        self._hits = []
        self._cur = -1

        self.search = Gtk.SearchEntry(
            placeholder_text="Highlight a key or word  —  super+b · screenshot · workspace · F11",
            hexpand=True,
        )
        self.search.add_css_class("keys-search")
        self.search.connect("search-changed", self._on_search)
        self.search.connect("activate", lambda *_: self._step(1))
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_search_key)
        self.search.add_controller(keys)
        self.body.append(self.search)

        if not sections:
            self.body.append(label("No keybinds found in "
                                   "~/.config/hypr/conf.d/keybinds.conf", "error"))
            return

        columns = hbox(26, "keys-cols")
        columns.set_homogeneous(True)   # equal columns, so neither one wraps early
        for group in _split(sections):
            col = vbox(2, "keys-col")
            col.set_hexpand(True)
            for pos, (name, items) in enumerate(group):
                head = label(name, "keys-cat")
                if pos == 0:
                    head.set_margin_top(0)   # CSS :first-child is out of dialect
                col.append(head)
                for combo, text in items:
                    col.append(self._row(combo, text))
            columns.append(col)

        self._columns = columns
        scroller = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
            propagate_natural_height=True,
            max_content_height=self._max_height(),
            child=columns,
        )
        scroller.add_css_class("keys-scroll")
        self._scroller = scroller
        self.body.append(scroller)

        self._total = sum(len(i) for _, i in sections)
        self._foot = label("", "keys-foot")
        self.body.append(self._foot)
        self._set_foot()

        # typing works the moment the card is up
        after(20, self.search.grab_focus)

    # -- internals ------------------------------------------------------
    def _row(self, combo, text):
        row = hbox(10, "keys-row")
        key = label(combo, "keys-combo")
        key.set_size_request(COMBO_W, -1)
        key.set_wrap(False)
        desc = label(text, "keys-desc")
        desc.set_size_request(DESC_W, -1)
        desc.set_hexpand(True)
        row.append(key)
        row.append(desc)
        self._rows.append({"row": row, "combo": key, "desc": desc,
                           "ctext": combo, "dtext": text,
                           "hay": f"{combo} {text}".lower()})
        return row

    # -- search (highlight only, nothing is hidden or moved) ------------
    @staticmethod
    def _mark(text, tokens):
        """Pango markup for `text` with every token occurrence highlighted."""
        low = text.lower()
        spans = []
        if len(low) == len(text):
            for tok in tokens:
                i = low.find(tok)
                while i != -1:
                    spans.append((i, i + len(tok)))
                    i = low.find(tok, i + len(tok))
        if not spans:
            return None
        spans.sort()
        merged = [list(spans[0])]
        for a, b in spans[1:]:
            if a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        out, pos = [], 0
        for a, b in merged:
            out.append(GLib.markup_escape_text(text[pos:a]))
            out.append('<span background="%s" foreground="%s">%s</span>'
                       % (HIT_BG, HIT_FG, GLib.markup_escape_text(text[a:b])))
            pos = b
        out.append(GLib.markup_escape_text(text[pos:]))
        return "".join(out)

    def _on_search(self, entry):
        tokens = entry.get_text().lower().replace("+", " ").split()
        self._hits, self._cur = [], -1
        for r in self._rows:
            hit = bool(tokens) and all(t in r["hay"] for t in tokens)
            for cls in ("hit", "cur"):
                r["row"].remove_css_class(cls)
            if tokens and not hit:
                r["row"].add_css_class("dim")
            else:
                r["row"].remove_css_class("dim")
            for lb, txt, k in ((r["combo"], r["ctext"], "combo"),
                               (r["desc"], r["dtext"], "desc")):
                markup = self._mark(txt, tokens) if hit else None
                if markup:
                    lb.set_markup(markup)
                else:
                    lb.set_text(txt)
            if hit:
                r["row"].add_css_class("hit")
                self._hits.append(r)
        if self._hits:
            self._step(1)
        else:
            self._scroller.get_vadjustment().set_value(0)
            self._set_foot(bool(tokens))

    def _step(self, direction):
        if not self._hits:
            return
        if self._cur >= 0:
            self._hits[self._cur]["row"].remove_css_class("cur")
        self._cur = (self._cur + direction) % len(self._hits)
        row = self._hits[self._cur]["row"]
        row.add_css_class("cur")
        self._reveal(row)
        self._set_foot(True)

    def _reveal(self, row):
        """Scroll just enough to bring `row` into the middle third of the view."""
        try:
            ok, _x, y = row.translate_coordinates(self._columns, 0, 0)
            if not ok:
                return
            adj = self._scroller.get_vadjustment()
            view = adj.get_page_size()
            top = adj.get_value()
            if y < top + view * 0.1 or y + row.get_height() > top + view * 0.9:
                adj.set_value(max(0, y - view / 3))
        except Exception:  # noqa: BLE001
            pass

    def _on_search_key(self, _c, keyval, _code, state):
        if keyval == Gdk.KEY_Escape:
            if self.search.get_text():
                self.search.set_text("")     # first Escape: clear the highlight
            else:
                self.dismiss()               # second Escape: close the card
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) \
                and state & Gdk.ModifierType.SHIFT_MASK:
            self._step(-1)
            return True
        return False

    def _set_foot(self, searching=False):
        if searching and self._hits:
            text = (f"match {self._cur + 1} of {len(self._hits)} · Enter next · "
                    "Shift+Enter previous · Esc clears")
        elif searching:
            text = "no match · Esc clears"
        else:
            text = (f"{self._total} entries · generated from conf.d/keybinds.conf · "
                    "type to highlight · Esc to close")
        self._foot.set_text(text)

    def _max_height(self):
        """Screen height less the bar and the card's own chrome."""
        try:
            monitors = Gdk.Display.get_default().get_monitors()
            heights = [monitors.get_item(i).get_geometry().height
                       for i in range(monitors.get_n_items())]
            return max(300, min(heights) - 190) if heights else 760
        except Exception:  # noqa: BLE001
            return 760


if __name__ == "__main__":
    if "--dump" in sys.argv:                 # headless check, no GTK window
        for name, items in hyprkeys.ordered_sections():
            print(f"== {name} ==")
            for combo, text in items:
                print(f"  {combo:<26} {text}")
    else:
        Keys().run()
