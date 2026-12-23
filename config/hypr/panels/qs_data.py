"""Quick Settings -- the data layer. No GTK: run it directly to print what the card would show.

    python3 ~/.config/hypr/panels/qs_data.py            # everything, as JSON
    python3 ~/.config/hypr/panels/qs_data.py search wifi

Every read is a short shell-out; `read_all()` fires them concurrently (`_panel.parallel`), so
the card's data arrives in ~the time of the slowest one. Nothing here changes the system: the
actions live in qs.py, and all of them are existing commands / scripts.

Notifications: mako keeps no timestamps and has no "clear history" command, so what the user
has cleared is remembered here, in ~/.local/state/quicksettings/seen.json (the highest id
cleared + ids dismissed one by one). mako ids only grow during a session; when mako restarts
they start again from 1, which `_seen()` detects (the newest id is below the watermark) and
resets.
"""

import glob
import json
import os
import re
import shutil
import sys
import time

import subprocess
from concurrent.futures import ThreadPoolExecutor


def out(argv, timeout=8):
    """stdout of a read command, "" on any failure (same contract as _panel.out, kept here so
    this module never imports GTK)."""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:  # noqa: BLE001
        return ""


def parallel(jobs, timeout=8):
    with ThreadPoolExecutor(max_workers=min(12, len(jobs) or 1)) as ex:
        futs = {k: ex.submit(out, v, timeout) for k, v in jobs.items()}
        return {k: f.result() for k, f in futs.items()}

HOME = os.path.expanduser("~")
SCRIPTS = os.path.join(HOME, ".config/hypr/scripts")
WB = os.path.join(HOME, ".config/waybar/scripts")
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(HOME, ".cache"),
                     "waybar-updates.json")
STATE_DIR = os.environ.get("QS_STATE_DIR") or os.path.join(HOME, ".local/state/quicksettings")
SEEN = os.path.join(STATE_DIR, "seen.json")
PROFILE = os.path.join(HOME, ".local/state/hypr-monitors/layers/10-profile.conf")
HYPRLOCK = os.path.join(HOME, ".config/hypr/hyprlock.conf")
NEUTRAL_K = 6500            # nightlight.sh NEUTRAL: at or above it the filter is off
VOL_MAX = 1.5               # the bar's swayosd --max-volume 150


# --------------------------------------------------------------------------- parsing helpers
def _vol(text):
    """`wpctl get-volume` -> (percent int, muted bool); (None, False) if unreadable."""
    m = re.search(r"Volume:\s*([\d.]+)", text or "")
    if not m:
        return None, False
    return round(float(m.group(1)) * 100), "[MUTED]" in text


def _uptime():
    try:
        s = int(float(open("/proc/uptime").read().split()[0]))
    except (OSError, ValueError):
        return ""
    d, h, m = s // 86400, s % 86400 // 3600, s % 3600 // 60
    return (f"{d}d {h}h" if d else f"{h}h {m}m" if h else f"{m}m")


def _user():
    import pwd
    pw = pwd.getpwuid(os.getuid())
    name = (pw.pw_gecos or "").split(",")[0].strip() or pw.pw_name
    return name, pw.pw_name


def avatar_path():
    """The lock screen's avatar (the `path` of hyprlock.conf's avatar `image {}` block, the
    picture Settings > Profile edits). None if missing."""
    try:
        text = open(HYPRLOCK, encoding="utf-8").read()
    except OSError:
        return None
    m = re.search(r"#[- ]*avatar[- ]*\n\s*image\s*\{(.*?)\}", text, re.S)
    if not m:
        return None
    p = re.search(r"^\s*path\s*=\s*(\S+)", m.group(1), re.M)
    if not p:
        return None
    path = os.path.expanduser(p.group(1))
    return path if os.path.isfile(path) else None


def _net(status, radio):
    """nmcli dev status -> {"kind": wifi|ethernet|off|none, "name": ..., "radio": bool}."""
    radio_on = radio.strip() == "enabled"
    wifi = eth = None
    for ln in status.splitlines():
        parts = ln.split(":", 2)
        if len(parts) < 3 or parts[1] != "connected":
            continue
        if parts[0] == "wifi" and not wifi:
            wifi = parts[2]
        elif parts[0] == "ethernet" and not eth:
            eth = parts[2]
    if eth and wifi:
        return {"kind": "ethernet", "name": f"Ethernet · {wifi}", "radio": radio_on}
    if eth:
        return {"kind": "ethernet", "name": "Ethernet", "radio": radio_on}
    if wifi:
        return {"kind": "wifi", "name": wifi, "radio": radio_on}
    return {"kind": "none" if radio_on else "off",
            "name": "Not connected" if radio_on else "Wi-Fi off", "radio": radio_on}


def _bt(show, connected):
    powered = bool(re.search(r"Powered:\s*yes", show or ""))
    names = [ln.split(" ", 2)[2] for ln in (connected or "").splitlines()
             if ln.startswith("Device ") and len(ln.split(" ", 2)) == 3]
    if not show:
        return {"powered": False, "state": "Unavailable", "devices": []}
    state = ", ".join(names) if (powered and names) else ("On" if powered else "Off")
    return {"powered": powered, "state": state, "devices": names}


def _profile_name():
    try:
        first = open(PROFILE, encoding="utf-8").readline()
    except OSError:
        return ""
    m = re.search(r"monitor-profile \(([\w-]+)\)", first)
    return m.group(1).replace("-", " ").capitalize() if m else ""


def _pa_list(js, kind):
    """pactl -f json list sinks|sources -> [(name, description)], monitors left out."""
    try:
        items = json.loads(js or "[]")
    except ValueError:
        return []
    res = []
    for d in items:
        if kind == "sources" and (d.get("monitor_source") or d["name"].endswith(".monitor")):
            continue
        res.append((d["name"], d.get("description") or d["name"]))
    return res


def _brightness(text):
    # brightnessctl -m: intel_backlight,backlight,18000,15%,120000
    try:
        return int(text.split(",")[3].rstrip("%"))
    except (IndexError, ValueError, AttributeError):
        return None


def _media(text):
    # playerctl metadata --format, fields joined by \x1f
    if not text:
        return None
    f = (text.split("\x1f") + [""] * 8)[:8]
    player, status, title, artist, art, length, pos, album = f
    if not (title or player):
        return None
    to_s = lambda v: int(v) / 1e6 if v.strip().isdigit() else 0.0  # noqa: E731
    art_path = None
    if art.startswith("file://"):
        from urllib.parse import unquote
        p = unquote(art[7:])
        art_path = p if os.path.isfile(p) else None
    return {"player": player.split(".")[0], "status": status, "title": title,
            "artist": artist, "album": album, "art": art_path,
            "length": to_s(length), "position": to_s(pos)}


def _devices(dump):
    """`upower -d` -> battery devices other than the laptop's own supply and the summary
    DisplayDevice. The device kind (headset, mouse, keyboard...) is the block's one line
    without a colon."""
    res = []
    for block in (dump or "").split("\n\n"):
        lines = block.splitlines()
        if not lines or not lines[0].startswith("Device:") or "DisplayDevice" in lines[0]:
            continue
        pct = re.search(r"^\s*percentage:\s*([\d.]+)%", block, re.M)
        if not pct or re.search(r"^\s*power supply:\s*yes", block, re.M):
            continue
        model = re.search(r"^\s*model:\s*(.+)$", block, re.M)
        kind = next((ln.strip() for ln in lines[1:] if ln.strip() and ":" not in ln), "")
        res.append({"name": model.group(1).strip() if model else kind.capitalize() or "Device",
                    "kind": kind, "percent": round(float(pct.group(1)))})
    return res


# --------------------------------------------------------------------------- notifications
def _load_seen():
    try:
        d = json.load(open(SEEN, encoding="utf-8"))
        return int(d.get("cleared", 0)), set(int(i) for i in d.get("hidden", []))
    except (OSError, ValueError, TypeError):
        return 0, set()


def save_seen(cleared, hidden):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = SEEN + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"cleared": cleared, "hidden": sorted(hidden)[-200:]}, fh)
    os.replace(tmp, SEEN)


def hide_notification(nid):
    cleared, hidden = _load_seen()
    hidden.add(int(nid))
    save_seen(cleared, hidden)


def clear_notifications(max_id):
    save_seen(max(int(max_id), _load_seen()[0]), set())


def _notifications(on_screen_js, history_js):
    def parse(js):
        try:
            return json.loads(js or "[]")
        except ValueError:
            return []
    live, hist = parse(on_screen_js), parse(history_js)
    every = live + hist
    newest = max((n.get("id", 0) for n in every), default=0)
    cleared, hidden = _load_seen()
    if every and newest < cleared:            # mako restarted: its ids began again at 1
        cleared, hidden = 0, set()
        save_seen(0, set())
    live_ids = {n.get("id") for n in live}
    res, seen_ids = [], set()
    for n in every:
        nid = n.get("id", 0)
        if nid in seen_ids or nid in hidden or (nid <= cleared and nid not in live_ids):
            continue
        seen_ids.add(nid)
        res.append({"id": nid, "app": n.get("app_name") or "", "summary": n.get("summary") or "",
                    "body": re.sub(r"<[^>]+>", "", n.get("body") or ""),
                    "urgency": n.get("urgency") or "normal",
                    "icon": n.get("app_icon") or "",
                    "actions": n.get("actions") or {}, "live": nid in live_ids})
    res.sort(key=lambda n: -n["id"])
    return res, newest


# --------------------------------------------------------------------------- system card
def _system(failed_sys, failed_usr, df):
    upd = {"count": 0, "official": 0, "aur": 0, "age": None}
    try:
        d = json.load(open(CACHE, encoding="utf-8"))
        upd.update({k: int(d.get(k) or 0) for k in ("count", "official", "aur")})
        upd["age"] = int(time.time() - os.path.getmtime(CACHE))
    except (OSError, ValueError, TypeError):
        pass
    failed = [("system", ln.split()[0]) for ln in failed_sys.splitlines() if ln.strip()] + \
             [("user", ln.split()[0]) for ln in failed_usr.splitlines() if ln.strip()]
    free = None
    try:
        used, avail = df.split()[-2:]
        free = 100 - int(used.rstrip("%"))
        avail_h = avail
    except (ValueError, AttributeError):
        avail_h = ""
    return {"updates": upd, "failed": failed, "disk_free": free, "disk_avail": avail_h}


# --------------------------------------------------------------------------- everything
def read_all():
    sink, source = "@DEFAULT_AUDIO_SINK@", "@DEFAULT_AUDIO_SOURCE@"
    fmt = "\x1f".join(["{{playerName}}", "{{status}}", "{{title}}", "{{artist}}",
                       "{{mpris:artUrl}}", "{{mpris:length}}", "{{position}}", "{{album}}"])
    r = parallel({
        "net": ["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION", "dev", "status"],
        "radio": ["nmcli", "radio", "wifi"],
        "bt_show": ["bluetoothctl", "show"],
        "bt_conn": ["bluetoothctl", "devices", "Connected"],
        "mode": ["makoctl", "mode"],
        "sunset": ["hyprctl", "hyprsunset", "temperature"],
        "awake": [os.path.join(SCRIPTS, "keep-awake.sh"), "status"],
        "awake_until": [os.path.join(SCRIPTS, "keep-awake.sh"), "until"],
        "game": [os.path.join(SCRIPTS, "game-mode.sh"), "status"],
        "power": ["powerprofilesctl", "get"],
        "vol": ["wpctl", "get-volume", sink],
        "mic": ["wpctl", "get-volume", source],
        "sinks": ["pactl", "-f", "json", "list", "sinks"],
        "sources": ["pactl", "-f", "json", "list", "sources"],
        "def_sink": ["pactl", "get-default-sink"],
        "def_source": ["pactl", "get-default-source"],
        "bright": ["brightnessctl", "-d", "intel_backlight", "-m"],
        "media": ["playerctl", "metadata", "--format", fmt],
        "upower": ["upower", "-d"],
        "n_live": ["makoctl", "list", "-j"],
        "n_hist": ["makoctl", "history", "-j"],
        "f_sys": ["systemctl", "--failed", "--no-legend", "--plain"],
        "f_usr": ["systemctl", "--user", "--failed", "--no-legend", "--plain"],
        "df": ["df", "--output=pcent,avail", "-h", "/"],
    })
    name, login = _user()
    sun = r["sunset"].strip()
    sun_k = int(sun) if sun.isdigit() else None
    vol, vol_mute = _vol(r["vol"])
    mic, mic_mute = _vol(r["mic"])
    notes, newest = _notifications(r["n_live"], r["n_hist"])
    return {
        "user": {"name": name, "login": login, "uptime": _uptime(), "avatar": avatar_path()},
        "net": _net(r["net"], r["radio"]),
        "bt": _bt(r["bt_show"], r["bt_conn"]),
        "dnd": "do-not-disturb" in r["mode"].split(),
        "night": {"on": sun_k is not None and sun_k < NEUTRAL_K, "kelvin": sun_k,
                  "available": shutil.which("hyprsunset") is not None},
        "awake": r["awake"].strip() == "on",
        "awake_until": _until(r["awake_until"]),
        "game": r["game"].strip() == "on",
        "power": r["power"].strip() or None,
        "layout": _profile_name(),
        "audio": {"vol": vol, "vol_mute": vol_mute, "mic": mic, "mic_mute": mic_mute,
                  "sinks": _pa_list(r["sinks"], "sinks"),
                  "sources": _pa_list(r["sources"], "sources"),
                  "sink": r["def_sink"].strip(), "source": r["def_source"].strip()},
        "bright": _brightness(r["bright"]),
        "media": _media(r["media"]),
        "devices": _devices(r["upower"]),
        "notes": notes, "notes_newest": newest,
        "system": _system(r["f_sys"], r["f_usr"], r["df"]),
    }


def read_media():
    """The 1 s media tick: just playerctl."""
    fmt = "\x1f".join(["{{playerName}}", "{{status}}", "{{title}}", "{{artist}}",
                       "{{mpris:artUrl}}", "{{mpris:length}}", "{{position}}", "{{album}}"])
    return _media(out(["playerctl", "metadata", "--format", fmt], timeout=3))


# --------------------------------------------------------------------------- in-place pages
# Reads for the pages the CONTROLS column flips into (qs.py `_open_page`, 2026-12-12).
MONITORS = os.path.join(SCRIPTS, "monitors")


def _until(txt):
    t = (txt or "").strip()
    return int(t) if t.isdigit() else None


def external_connected():
    """An external screen is plugged in (monitors/lib.sh external_connected: DRM status)."""
    for p in glob.glob("/sys/class/drm/card*-*/status"):
        if "eDP" in p:
            continue
        try:
            if open(p, encoding="ascii").read().strip() == "connected":
                return True
        except OSError:
            pass
    return False


def read_layout():
    """Screen layout page: monitor-status's summary lines + whether an external is plugged in."""
    lines = out([os.path.join(MONITORS, "monitor-status")], timeout=4).strip().splitlines()
    # "Profile : laptop  (1 active)" -> ("laptop", "1 active"); anything else -> no profile
    m = re.match(r"\s*Profile\s*:\s*(\S+)\s*(?:\((.*)\))?", lines[0]) if lines else None
    return {"profile": m.group(1) if m else "", "count": (m.group(2) or "") if m else "",
            "status": lines, "external": external_connected()}


def read_clipboard(limit=60):
    """cliphist entries, newest first: [(raw line, preview, is_image)]. The raw line is what
    `cliphist decode` takes on stdin."""
    rows = []
    for ln in out(["cliphist", "list"], timeout=4).splitlines()[:limit]:
        _id, _, prev = ln.partition("\t")
        img = prev.startswith("[[ binary data")
        if img:
            m = re.search(r"binary data\s+(.*?)\s*\]\]", prev)
            prev = "Image · " + (m.group(1) if m else "")
        rows.append((ln, " ".join(prev.split()), img))
    return rows


def calc(expr):
    """qalc's one-line answer for expr, or "" (qalc -t prints just the result)."""
    if not expr.strip():
        return ""
    # "--": an expression starting with "-" is not an option. No LD_PRELOAD (QS runs with the
    # layer-shell one, which loads GTK into every qalc: ~35 ms per keystroke). Env built per call.
    env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
    try:
        r = subprocess.run(["qalc", "-t", "--", expr], capture_output=True, text=True,
                           timeout=3, env=env)
    except (OSError, subprocess.SubprocessError):
        return ""
    lines = r.stdout.strip().splitlines() if r.returncode == 0 else []
    return lines[-1].strip() if lines else ""


# --------------------------------------------------------------------------- search
PANELS = os.path.dirname(os.path.abspath(__file__))
CP = os.path.join(HOME, ".config/controlpanel")

# Controls: (title, what it does, extra search words, action). The action is an argv list
# (spawned detached), or a string naming a tile action in qs.py ("tile:<id>") or a page the
# CONTROLS column flips into ("page:<id>", qs.py PAGES).
CONTROLS = [
    ("Wi-Fi", "Networks, hotspot, QR", "network wireless internet ssid connect hotspot",
     "page:wifi"),
    ("Bluetooth", "Devices, pairing", "bt headset headphones pair connect",
     "page:bt"),
    ("Do not disturb", "Silence notifications", "dnd notifications quiet mute focus", "tile:dnd"),
    ("Night light", "Warm the screen", "nightlight blue light filter warm hyprsunset", "tile:night"),
    ("Night light: warmth & dimming", "Quick slider: how warm, how dim",
     "nightlight warmth kelvin temperature dim adjust strength too orange",
     "page:night"),
    ("Keep awake", "Don't lock or sleep on idle", "caffeine inhibit idle screensaver awake",
     "tile:awake"),
    ("Keep awake for…", "30 min, 1 h, 2 h, or until turned off",
     "caffeine inhibit idle awake timer minutes hour duration", "page:awake"),
    ("Power mode", "Power saver, balanced, performance",
     "power profile performance balanced saver battery", "page:power"),
    ("Game mode", "No animations, blur, gaps; performance", "game gaming fps performance",
     "tile:game"),
    ("Screen layout", "Extend, mirror, laptop only, scale, refresh rate",
     "display monitor screen layout mirror extend scale refresh rate hz", "page:layout"),
    ("Clipboard", "Clipboard history", "clipboard paste copy history cliphist", "page:clip"),
    ("Calculator", "Quick sums; Enter copies", "calculator calc math qalculate qalc",
     "page:calc"),
    ("Qalculate!", "The full calculator app", "calculator qalculate", ["qalculate-gtk"]),
    ("Keybinds", "Hyprland cheatsheet", "keys shortcuts keybinds hotkeys cheatsheet",
     [os.path.join(PANELS, "launch"), "keys"]),
    ("Terminal commands", "Command cheatsheet", "commands shell terminal cheatsheet",
     [os.path.join(PANELS, "launch"), "cmds"]),
    ("Settings", "Open Settings", "settings preferences control panel config",
     [os.path.join(CP, "controlpanel")]),
    ("Looks", "Themes & wallpapers", "theme look wallpaper colours appearance",
     [os.path.join(CP, "looks")]),
    ("Apps & storage", "Installed, running, cleanup", "apps applications uninstall storage cleanup",
     [os.path.join(CP, "controlpanel"), "--page", "Apps & Storage"]),
    ("Audio mixer", "pavucontrol", "audio sound volume mixer devices output input",
     ["pavucontrol"]),
    ("EasyEffects", "Equalizer & effects", "equalizer eq effects easyeffects", ["easyeffects"]),
    ("Update system", "Run the upgrade", "updates upgrade pacman paru packages",
     [os.path.join(WB, "updates-run.sh")]),
    ("Check for updates", "Re-check pending updates", "updates check refresh", "check-updates"),
    ("Restore notification", "Bring back the last one", "notification restore mako",
     ["makoctl", "restore"]),
    ("Lock screen", "Lock now", "lock screen hyprlock", ["loginctl", "lock-session"]),
    ("Power menu", "Log out, reboot, shut down", "power off shutdown reboot logout suspend",
     ["wlogout"]),
    ("Dashboard", "Tasks, Pomodoro, stats", "dashboard tasks pomodoro routine stats",
     [os.path.join(HOME, ".config/taskbar/dashboard")]),
]


def matcher(query):
    """Word-start matching (as cmds_data.matcher): every token must start some word."""
    toks = [t for t in re.split(r"\s+", query.lower().strip()) if t]

    def ok(text):
        t = text.lower()
        # "Wi-Fi" must answer both "wi" and "wifi": index each word with and without hyphens
        words = re.findall(r"[\w'.+]+", t) + re.findall(r"[\w'.+]+", t.replace("-", ""))
        return all(any(w.startswith(t) for w in words) for t in toks)
    return ok if toks else (lambda _t: False)


def search_controls(query):
    ok = matcher(query)
    return [c for c in CONTROLS if ok(f"{c[0]} {c[1]} {c[2]}")]


def search_settings(query, limit=8):
    """schema.search() from the Settings app (GTK-free, ~60 ms import)."""
    if CP not in sys.path:
        sys.path.append(CP)
    try:
        import schema
        return schema.search(query, limit=limit)
    except Exception:  # noqa: BLE001
        return []


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "search":
        q = " ".join(sys.argv[2:])
        print("controls:", [c[0] for c in search_controls(q)])
        print("settings:", [(h.page, h.label) for h in search_settings(q)])
    else:
        t = time.time()
        d = read_all()
        print(json.dumps(d, indent=1, default=str))
        print(f"# read in {time.time() - t:.2f}s", file=sys.stderr)
