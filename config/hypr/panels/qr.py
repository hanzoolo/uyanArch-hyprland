"""Wi-Fi provisioning QR: build the WIFI: string, render to a Gdk.Texture.

Renderer preference: python-segno (pure python) -> qrencode binary -> None.
Only ever called with credentials the user already owns (the currently
connected network, via `nmcli device wifi show-password`, or the hotspot the
user configured here). Saved-but-inactive passwords are never extracted.
"""

import io
import shutil
import subprocess

from gi.repository import Gdk, GLib


def wifi_string(ssid: str, password: str, auth: str = "WPA", hidden: bool = False) -> str:
    def esc(s: str) -> str:
        return s.translate(str.maketrans({c: "\\" + c for c in '\\;,:"'}))

    open_net = (not password) or auth.upper() in ("", "NONE", "OPEN", "--")
    parts = ["T:nopass" if open_net else "T:WPA", f"S:{esc(ssid)}"]
    if not open_net:
        parts.append(f"P:{esc(password)}")
    if hidden:
        parts.append("H:true")
    return "WIFI:" + ";".join(parts) + ";;"


def _png_segno(data: str, scale: int, border: int):
    try:
        import segno
    except ImportError:
        return None
    buf = io.BytesIO()
    segno.make(data, error="m").save(buf, kind="png", scale=scale, border=border)
    return buf.getvalue()


def _png_qrencode(data: str, scale: int, border: int):
    exe = shutil.which("qrencode")
    if not exe:
        return None
    try:
        r = subprocess.run(
            [exe, "-t", "PNG", "-o", "-", "-s", str(scale), "-m", str(border)],
            input=data.encode(), capture_output=True, timeout=5,
        )
        return r.stdout if r.returncode == 0 else None
    except Exception:  # noqa: BLE001
        return None


def texture(data: str, scale: int = 7, border: int = 2):
    """Return (Gdk.Texture | None, error_message | None)."""
    png = _png_segno(data, scale, border) or _png_qrencode(data, scale, border)
    if png is None:
        return None, "install python-segno (or qrencode) for QR codes"
    try:
        return Gdk.Texture.new_from_bytes(GLib.Bytes.new(png)), None
    except GLib.Error as exc:
        return None, str(exc)
