# uyanArch · Hyprland

The Hyprland session behind uyanArch: keybinds that describe themselves, a layered monitor manager, a lock screen with a glass card, screen shaders, and a set of GTK4 panels: Quick Settings, Wi-Fi, Bluetooth, night light, an Alt+Tab switcher with live previews, and two searchable cheat sheets.

![The desktop: tiled terminals and editor under the pill bar](docs/screenshots/desktop-tokyo.jpg)

![Quick Settings open over the desktop](docs/screenshots/quick-settings-tokyo.jpg)

*Part of [uyanArch](https://github.com/hanzoolo/uyanArch), a hand-built Arch Linux + Hyprland desktop. Real captures of this setup running with demo data.*

## Looks

<p align="center">
  <img src="docs/screenshots/desktop-cyberpunk.jpg" width="49%" alt="Cyberpunk desktop">
  <img src="docs/screenshots/desktop-daylight.jpg" width="49%" alt="Daylight desktop">
</p>
<p align="center">
  <img src="docs/screenshots/quick-settings-cyberpunk.jpg" width="49%" alt="Quick Settings, Cyberpunk">
  <img src="docs/screenshots/quick-settings-daylight.jpg" width="49%" alt="Quick Settings, Daylight">
</p>

## Panels

<p align="center">
  <img src="docs/screenshots/alt-tab.jpg" width="49%" alt="Alt+Tab with live previews">
  <img src="docs/screenshots/wifi.jpg" width="49%" alt="Wi-Fi panel">
</p>
<p align="center">
  <img src="docs/screenshots/bluetooth.jpg" width="49%" alt="Bluetooth panel">
  <img src="docs/screenshots/night-light.jpg" width="49%" alt="Night light">
</p>

## Why I made it

I was used to how Windows 11 handles the touchpad and window switching, because it is quick and convenient, and I wanted that comfort on Hyprland. That is why Alt+Tab shows window previews and the touchpad gestures follow the Windows 11 layout. The panels are there so everyday things (Wi-Fi, Bluetooth, sound, night light) are one click away without a full desktop environment.

## What's in it

| | |
|---|---|
| `hyprland.conf`, `conf.d/` | the session: keybinds, window rules, autostart, input, touchpad gestures |
| `monitors.conf` + `scripts/monitors/` | layered monitor config: profiles, refresh rate per screen, hotplug, lid, mirror, scale |
| `hypridle.conf`, `hyprlock.conf` | idle timers and a lock screen with a status line, avatar and quotes |
| `shaders/`, `scripts/*-daemon.sh` | the Cyberpunk look's screen shader, glitch and cursor-motion effects |
| `panels/` | GTK4 layer-shell panels (Python): Quick Settings, Wi-Fi, Bluetooth, night light, keys, commands |
| `switcher/` | Alt+Tab with live window previews |
| `scripts/update/` | `arch-update` (Arch news, snapshot, upgrade, then a SAFE / DO NOT REBOOT check) and `rescue` (a report when the desktop comes up broken; `rescue-check.service` opens it by itself) |
| `panels/pill-fill` | paints each window's own colours down beside the Waybar pill, so windows seem to reach the bar |

## Highlights

- **Quick Settings** behind the Arch logo: tiles (network, Bluetooth, do not disturb, keep awake, night light, screen layout, power mode, game mode, clipboard, calculator) whose › flips the column into that control's page, plus sliders, media, device batteries, pending updates, notifications, and one search box over settings, apps and controls.
- **Keybinds that describe themselves.** Every bind carries a `#:` note, and **SUPER+/** turns them into a searchable cheat sheet. **SUPER+SHIFT+/** is a terminal command sheet with an example for each command and warnings where they matter.
- **Alt+Tab like Windows**: a row of live window previews (`grim -T`) from every workspace, most recent first. A quick tap just swaps windows, and a 3-finger slide on the touchpad drives it too.
- **Monitor profiles**: extend left/right/top/bottom, external only, laptop only, mirror. Plugging a screen in extends automatically; a new refresh rate reverts in 15 s unless you press Keep.
- **Close with a confirm**: SUPER+Q asks first (an idle terminal closes at once), with per-app rules in Settings.
- **Night light** via hyprsunset: warmth 1500–6000 K, dimming, presets, a daily schedule, and a hold-to-compare button.

<p align="center">
  <img src="docs/screenshots/keybinds.jpg" width="49%" alt="Keybind cheat sheet (SUPER+/)">
  <img src="docs/screenshots/commands.jpg" width="49%" alt="Terminal command cheat sheet (SUPER+SHIFT+/)">
</p>

## Keys you'll use first

| Keys | |
|---|---|
| SUPER+/ | every keybind, searchable |
| SUPER+Enter · SUPER+Space | terminal (foot) · app launcher (rofi) |
| SUPER+D · SUPER+I | dashboard · settings |
| SUPER+SHIFT+W | Looks: themes + wallpaper sets |
| SUPER+Q | close the window (asks first) |
| SUPER+L · SUPER+SHIFT+L | lock · screens off |
| SUPER+V | clipboard history |
| Alt+Tab | window switcher with previews |
| SUPER+1…5 · SUPER+ALT+1…5 | workspace · move window there |
| Print | screenshot a region to ~/Pictures/Screenshots |

The app keys (browser, editor, file manager…) are in `conf.d/keybinds.conf`. Change them to the apps you use.

## Install

Pair this with [uyanArch-waybar](https://github.com/hanzoolo/uyanArch-waybar) and [uyanArch-settings](https://github.com/hanzoolo/uyanArch-settings) (the panels use its theme and night-light modules). The [hub installer](https://github.com/hanzoolo/uyanArch) installs everything in order.

```sh
git clone https://github.com/hanzoolo/uyanArch-hyprland
cd uyanArch-hyprland
./install.sh --dry-run    # see what it would change
./install.sh              # copy into ~/.config (existing files are backed up first)
./install.sh --enable     # …and enable the panel services (Alt+Tab, Quick Settings hover, pill fill)
```

Packages: `hyprland hyprlock hypridle hyprsunset hyprshutdown uwsm awww swayosd python-gobject python-cairo gtk4 gtk4-layer-shell networkmanager bluez-utils brightnessctl playerctl wireplumber grim slurp wl-clipboard cliphist libqalculate jq upower power-profiles-daemon qrencode ttf-jetbrains-mono-nerd papirus-icon-theme`, plus `nbfc-linux` (AUR) for laptop fan modes.

**Adjust for your machine:** `monitors.conf` (your screens' names and modes; `hyprctl monitors` lists them), the app keys in `conf.d/keybinds.conf`, and the fan scripts (they drive NBFC, which needs a config for your laptop model). The session starts with `uwsm start hyprland` from a TTY; no display manager is needed.

## Uninstall

```sh
./uninstall.sh
```

## Notes

- Built on **Hyprland 0.56.2**. 0.57 moves to a Lua config, so this setup stays on 0.56 for now.
- The panels are plain Python + GTK 4 with `gtk4-layer-shell`. `_panel.py` gives them one base: layer shell, debounce, and never two open at once.
- `startup.sh` and `exec-once` start Waybar, mako, the monitor watcher, hypridle, wallpaper rotation and the dashboard.

## License

MIT, see [LICENSE](LICENSE).
