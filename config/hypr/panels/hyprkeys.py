"""Parse the Hyprland keybind configuration into cheatsheet rows.

The config is the source of truth: `keys.py` renders whatever this returns, so
a bind added, removed or re-keyed in `conf.d/keybinds.conf` shows up in the
cheatsheet with no second place to edit. Nothing here imports GTK -- run it
standalone to see the table:

    python3 ~/.config/hypr/panels/hyprkeys.py

What is read
------------
`variables.conf`   -- the `$var = value` table, so `$mainMod` / `$terminal` /
                      `$volUp` … resolve to what Hyprland actually runs.
`conf.d/keybinds.conf`
                   -- every `bind*` line, plus two things the file already
                      carries: the `# ==== SECTION ====` banners (used as the
                      category fallback) and, new, an optional description.

Describing a bind
-----------------
Dispatcher binds (`workspace`, `movefocus`, `killactive`, …) describe
themselves from DISPATCH below -- no annotation needed, ever.

`exec` binds run arbitrary commands, so they carry their own one-line
description as a trailing `#:` comment in keybinds.conf:

    bind = $mainMod, B, exec, $browser    #: Web browser (Floorp)

and may override the category when the section banner would put them in the
wrong one:

    bind = $mainMod, Return, exec, $terminal   #: [Applications] Terminal (foot)

An `exec` bind with no `#:` still appears -- described by its own command, so a
new bind is never silently missing, only tersely labelled.

Folding
-------
Runs of adjacent binds that differ only by a digit (workspaces), an arrow
(focus/swap/resize) or scroll direction collapse into one row: 19 workspace
binds read as 6 lines. Only dispatcher binds fold -- `exec` binds each mean
something different (the SUPER+SHIFT+1/2/3 fan modes) and always stand alone.
"""

import os
import re

HYPR = os.path.expanduser("~/.config/hypr")
VARS_CONF = os.path.join(HYPR, "variables.conf")
BINDS_CONF = os.path.join(HYPR, "conf.d", "keybinds.conf")
GESTURES_CONF = os.path.join(HYPR, "conf.d", "gestures.conf")

# display order of the categories in the cheatsheet
# Media sits before System so the two-column split in keys.py lands evenly --
# the columns are filled in this order and kept whole.
CATEGORIES = ["Windows", "Window switcher", "Workspaces", "Applications",
              "Media", "System", "Screens & Monitors", "Touchpad", "Other"]

# `# ==== BANNER ====` in keybinds.conf -> category, when nothing better applies
SECTION_CATEGORY = {
    "CORE": "System",
    "APPS": "Applications",
    "WORKSPACES": "Workspaces",
    "MONITORS": "Screens & Monitors",
    "SCREENSHOTS": "System",
    "MOUSE WINDOW CONTROL": "Windows",
    "AUDIO": "Media",
    "BRIGHTNESS": "System",
    "MEDIA": "Media",
    "SCRATCHPAD TERMINAL": "Workspaces",
    "FAN CONTROL": "System",
    "WINDOW FOCUS / MOVEMENT": "Windows",
    "CLIPBOARD HISTORY": "System",
    "CHEATSHEET": "System",
}

WINDOW_DISPATCHERS = {
    "killactive", "movefocus", "swapwindow", "resizeactive", "cyclenext",
    "fullscreen", "togglefloating", "pin", "centerwindow", "togglesplit",
}
WORKSPACE_DISPATCHERS = {
    "workspace", "movetoworkspace", "movetoworkspacesilent",
    "togglespecialworkspace", "workspacesilent",
}
MONITOR_DISPATCHERS = {"focusmonitor", "swapactiveworkspaces", "moveworkspacetomonitor"}

DIRECTION = {"l": "left", "r": "right", "u": "up", "d": "down"}

# per dispatcher: how one bind reads, and how a folded run of them reads.
# "one" may use {arg} / {dir}; the fold keys may use {keys}.
DISPATCH = {
    "workspace": {
        "one": "Switch to workspace {arg}",
        "digits": "Switch to workspace {keys}",
        "scroll": "Next / previous workspace",
    },
    "movetoworkspace": {
        "one": "Move window to workspace {arg}, and follow it",
        "digits": "Move window to workspace {keys}, and follow it",
    },
    "movetoworkspacesilent": {
        "one": "Move window to workspace {arg}, stay here",
        "digits": "Move window to workspace {keys}, stay here",
    },
    "togglespecialworkspace": {"one": "Toggle the {arg} scratchpad"},
    "killactive": {"one": "Close the focused window"},
    "movefocus": {
        "one": "Focus the window to the {dir}",
        "arrows": "Move focus between windows",
    },
    "swapwindow": {
        "one": "Swap with the window to the {dir}",
        "arrows": "Swap the focused window with its neighbour",
    },
    "resizeactive": {
        "one": "Resize the focused window",
        "arrows": "Resize the focused window (hold to repeat)",
    },
    "cyclenext": {
        "one": "Cycle window focus",
        "scroll": "Cycle focus through this workspace's windows",
    },
    "focusmonitor": {"one": "Focus the {dir}-hand monitor"},
    # `movewindow mon:l` is a monitor move; a bare direction is a tile move
    "movewindow": {"one": "Move window {dir}"},
    "movewindow:mon": {"one": "Move the window to the {dir}-hand monitor"},
}

# `bindm` -- the dispatcher name is the whole meaning
MOUSE_DISPATCH = {
    "movewindow": "Drag the window under the cursor",
    "resizewindow": "Resize the window under the cursor",
}

KEY_LABEL = {
    "Return": "Enter", "space": "Space", "slash": "/", "comma": ",",
    "period": ".", "minus": "-", "equal": "=", "grave": "`",
    "bracketleft": "[", "bracketright": "]", "semicolon": ";",
    "apostrophe": "'", "backslash": "\\",
    "left": "←", "right": "→", "up": "↑", "down": "↓",
    "mouse_up": "Scroll ↑", "mouse_down": "Scroll ↓",
    "mouse:272": "Left-drag", "mouse:273": "Right-drag",
    "XF86AudioRaiseVolume": "Volume +", "XF86AudioLowerVolume": "Volume −",
    "XF86AudioMute": "Mute", "XF86AudioPlay": "Play / Pause",
    "XF86AudioNext": "Next track", "XF86AudioPrev": "Previous track",
    "XF86MonBrightnessUp": "Brightness +",
    "XF86MonBrightnessDown": "Brightness −",
    "XF86TouchpadToggle": "Touchpad key",
    "switch:on:Lid Switch": "Lid close", "switch:off:Lid Switch": "Lid open",
}
MOD_LABEL = {"SUPER": "Super", "SHIFT": "Shift", "ALT": "Alt", "CTRL": "Ctrl",
             "CONTROL": "Ctrl", "MOD1": "Alt", "MOD4": "Super"}

ARROWS = ("left", "right", "up", "down")


class Bind:
    __slots__ = ("flag", "mods", "key", "dispatcher", "arg",
                 "desc", "category", "section")

    def __init__(self, flag, mods, key, dispatcher, arg, desc, category, section):
        self.flag = flag                # "" / "e" / "r" / "l" / "m"
        self.mods = mods                # ["SUPER", "SHIFT"]
        self.key = key
        self.dispatcher = dispatcher
        self.arg = arg
        self.desc = desc                # from a `#:` comment, else None
        self.category = category        # from `#: [Cat]`, else None
        self.section = section


# --------------------------------------------------------------------------- #
# reading the config                                                          #
# --------------------------------------------------------------------------- #
def read_vars(path=VARS_CONF):
    """The `$name = value` table from variables.conf."""
    table = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line.startswith("$"):
                    continue
                name, _, value = line.partition("=")
                name = name.strip()
                value = value.split("#")[0].strip() if "#" in value else value.strip()
                if name and value:
                    table[name] = value
    except OSError:
        pass
    return table


def expand(text, table):
    """Resolve $vars, longest name first so $volUp beats a hypothetical $vol."""
    for _ in range(5):
        before = text
        for name in sorted(table, key=len, reverse=True):
            if name in text:
                text = text.replace(name, table[name])
        if text == before:
            break
    return text


def _logical_lines(path):
    """Yield (text, section) with `\\` continuations joined and banners tracked."""
    banner = re.compile(r"^#\s*=+\s*(.*?)\s*=+\s*$")
    section, state = "", 0        # 0 idle, 1 saw opener, 2 saw the name
    buf = ""
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.rstrip("\n")
            if buf:
                buf = buf[:-1].rstrip() + " " + line.strip()
            else:
                stripped = line.strip()
                if stripped.startswith("#"):
                    m = banner.match(stripped)
                    if m:
                        if m.group(1):
                            section, state = m.group(1), 0
                        else:
                            state = 0 if state == 2 else 1
                    elif state == 1:
                        section, state = stripped.lstrip("#").strip(), 2
                    else:
                        state = 0
                    continue
                if not stripped:
                    continue
                buf = stripped
            if buf.endswith("\\"):
                continue
            yield buf, section
            buf = ""
    if buf:
        yield buf, section


def parse_binds(path=BINDS_CONF, table=None):
    """Every bind in the config, in file order."""
    table = read_vars() if table is None else table
    bind_re = re.compile(r"^bind([a-z]*)\s*=\s*(.*)$")
    cat_re = re.compile(r"^\[(.+?)\]\s*(.*)$")
    submap_re = re.compile(r"^submap\s*=\s*(\S+)")
    binds = []
    submap = "reset"

    for text, section in _logical_lines(path):
        sm = submap_re.match(text)
        if sm:
            submap = sm.group(1)
            continue
        if submap != "reset":
            continue          # keys that exist only inside a mode (the Alt+Tab switcher's)
        m = bind_re.match(text)
        if not m:
            continue
        flag, value = m.group(1), m.group(2)

        desc = category = None
        if "#:" in value:
            value, _, note = value.partition("#:")
            note = note.strip()
            cm = cat_re.match(note)
            if cm:
                category, note = cm.group(1).strip(), cm.group(2).strip()
            desc = note or None

        parts = [p.strip() for p in expand(value, table).split(",", 3)]
        while len(parts) < 4:
            parts.append("")
        mods_raw, key, dispatcher, arg = parts
        if not key or not dispatcher:
            continue
        if dispatcher == "submap" or desc == "-":
            continue          # plumbing: entering a mode, or a bind marked `#: -` (hidden)
        mods = [w.upper() for w in mods_raw.replace("+", " ").split() if w]
        binds.append(Bind(flag, mods, key, dispatcher, arg, desc, category, section))
    return binds


GESTURE_DIRS = {"left": "←", "l": "←", "right": "→", "r": "→", "up": "↑", "u": "↑",
                "down": "↓", "d": "↓", "horizontal": "← →", "horiz": "← →",
                "vertical": "↑ ↓", "vert": "↑ ↓", "swipe": "swipe", "pinch": "pinch",
                "pinchin": "pinch in", "zoomin": "pinch in",
                "pinchout": "pinch out", "zoomout": "pinch out"}


def cheatsheet_comments(path, default):
    """[(category, combo, description)] from `# cheatsheet: [Category] <combo> | <description>`
    comment lines: rows for controls no bind or `gesture =` line describes -- keys that only work
    inside the Alt+Tab switcher, releasing Alt, the touchpad slide the switcher daemon reads
    itself. `[Category]` is optional (``default`` without). _logical_lines skips comments, so
    these are read here."""
    doc_re = re.compile(r"^#\s*cheatsheet:\s*(?:\[(.+?)\]\s*)?(.+?)\s*\|\s*(.+)$")
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = doc_re.match(line.strip())
            if m:
                out.append(((m.group(1) or default).strip(), m.group(2), m.group(3).strip()))
    return out


def parse_gestures(path=GESTURES_CONF):
    """[(combo, description)] for each `gesture =` line in gestures.conf. The description is
    the line's `#:` note, else the action itself. (`# cheatsheet:` rows: cheatsheet_comments.)"""
    gesture_re = re.compile(r"^gesture[a-z]*\s*=\s*(.*)$")
    out = []
    if not os.path.exists(path):
        return out
    for text, _section in _logical_lines(path):
        m = gesture_re.match(text)
        if not m:
            continue
        value, _, note = m.group(1).partition("#:")
        value = value.split("#", 1)[0]            # a plain trailing comment
        parts = [p.strip() for p in value.split(",")]
        if len(parts) < 3:
            continue
        fingers, direction, rest = parts[0], parts[1].lower(), parts[2:]
        mods = []
        while rest and rest[0].startswith(("mod:", "scale:")):  # gesture options
            if rest[0].startswith("mod:"):
                mods = [w.upper() for w in rest[0][4:].replace("+", " ").split()]
            rest = rest[1:]
        if not rest or rest[0] == "unset":
            continue
        action = ", ".join(p for p in rest if p)
        what = f"{fingers} fingers {GESTURE_DIRS.get(direction, direction)}"
        combo = combo_label(mods, what) if mods else what
        out.append((combo, note.strip() or action))
    return out


# --------------------------------------------------------------------------- #
# describing and classifying                                                  #
# --------------------------------------------------------------------------- #
def classify(b):
    if b.category:
        return b.category
    if b.flag == "m":
        return "Windows"
    d = b.dispatcher
    if d in WORKSPACE_DISPATCHERS:
        return "Workspaces"
    if d in WINDOW_DISPATCHERS:
        return "Windows"
    if d in MONITOR_DISPATCHERS:
        return "Screens & Monitors"
    if d == "movewindow":
        return "Screens & Monitors" if b.arg.startswith("mon:") else "Windows"
    return SECTION_CATEGORY.get(b.section.upper(), "Other")


def _shorten_command(cmd, limit=48):
    """Last-resort label for an `exec` bind with no `#:` description."""
    cmd = re.sub(r"\s+", " ", cmd).strip()
    cmd = re.sub(r"^(bash|sh) -c ", "", cmd)
    cmd = cmd.replace(os.path.expanduser("~"), "~")
    return cmd if len(cmd) <= limit else cmd[: limit - 1] + "…"


def describe(b, fold=None, keys_label=""):
    """One line of English for a bind (or a folded run of them)."""
    if b.desc:
        return b.desc
    if b.flag == "m":
        return MOUSE_DISPATCH.get(b.dispatcher, b.dispatcher)
    name = b.dispatcher
    if name == "movewindow" and b.arg.startswith("mon:"):
        name = "movewindow:mon"
    tpl = DISPATCH.get(name)
    if tpl:
        text = tpl.get(fold) if fold else None
        text = text or tpl["one"]
        return text.format(arg=b.arg or "", keys=keys_label,
                           dir=DIRECTION.get(b.arg.replace("mon:", ""), b.arg))
    if b.dispatcher == "exec":
        return _shorten_command(b.arg)
    return f"{b.dispatcher} {b.arg}".strip()


def key_label(key):
    return KEY_LABEL.get(key, key)


def combo_label(mods, key_text):
    parts = [MOD_LABEL.get(m, m.title()) for m in mods]
    parts.append(key_text)
    return " + ".join(p for p in parts if p)


# --------------------------------------------------------------------------- #
# folding                                                                     #
# --------------------------------------------------------------------------- #
def _fold_kind(keys):
    if len(keys) < 2:
        return None
    if all(len(k) == 1 and k.isdigit() for k in keys):
        return "digits"
    if all(k in ARROWS for k in keys):
        return "arrows"
    if all(k in ("mouse_up", "mouse_down") for k in keys):
        return "scroll"
    return None


def _fold_label(kind, keys):
    if kind == "digits":
        return f"{keys[0]}–{keys[-1]}"
    if kind == "arrows":
        return "← ↑ ↓ →"
    return "Scroll ↑↓"


def rows():
    """{category: [(combo, description), …]} -- what the cheatsheet renders."""
    binds = parse_binds()
    out = {c: [] for c in CATEGORIES}

    i = 0
    while i < len(binds):
        b = binds[i]
        cat = classify(b)

        # how far does an identical, foldable run reach?
        j = i + 1
        if b.dispatcher != "exec" and b.flag != "m":
            while j < len(binds):
                n = binds[j]
                if (n.dispatcher != b.dispatcher or n.mods != b.mods
                        or n.flag != b.flag or classify(n) != cat):
                    break
                j += 1

        keys = [x.key for x in binds[i:j]]
        kind = _fold_kind(keys)
        if kind:
            label = _fold_label(kind, keys)
            out.setdefault(cat, []).append(
                (combo_label(b.mods, label), describe(b, kind, label)))
            i = j
        else:
            out.setdefault(cat, []).append(
                (combo_label(b.mods, key_label(b.key)), describe(b)))
            i += 1

    for cat, combo, desc in (cheatsheet_comments(BINDS_CONF, "Other")
                             + cheatsheet_comments(GESTURES_CONF, "Touchpad")):
        out.setdefault(cat, []).append((combo, desc))
    out.setdefault("Touchpad", []).extend(parse_gestures())
    return {c: v for c, v in out.items() if v}


def ordered_sections():
    """[(category, [(combo, description), …]), …] in CATEGORIES order."""
    data = rows()
    known = [(c, data[c]) for c in CATEGORIES if c in data]
    extra = [(c, v) for c, v in data.items() if c not in CATEGORIES]
    return known + extra


if __name__ == "__main__":
    total = 0
    for name, items in ordered_sections():
        print(f"\n== {name} ==")
        for combo, text in items:
            total += 1
            print(f"  {combo:<28} {text}")
    print(f"\n{total} rows")
