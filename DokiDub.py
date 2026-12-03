"""DokiDub Launcher: Fish Audio voices for Doki Doki Literature Club (base game or Blue Skies).

Windows, Python 3. Packages: pillow (sprites and tray icon), pystray (optional tray icon).
The UI is drawn on a plain tkinter canvas. All settings live in %APPDATA%\\DokiDub\\launcher.json.
"""
import io
import json
import math
import os
import pickle
import queue
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
import wave
import zlib
from array import array

import tkinter as tk
from tkinter import filedialog, messagebox

try:
    import winsound
except ImportError:
    winsound = None

try:
    import winreg
except ImportError:
    winreg = None

try:
    from PIL import Image, ImageDraw, ImageTk
except ImportError:
    Image = ImageDraw = ImageTk = None

try:
    import pystray
except ImportError:
    pystray = None

APP_NAME = "DokiDub"
VERSION = "1.1.4"
UPDATE_REPO = "doomAWL2/DokiDub"
UPDATE_ASSET = "DokiDub_Installer.exe"
GAME_FOLDER_NAME = "Doki Doki Literature Club"
EXE_NAME = "DDLC.exe"
BLUE_SKIES_MIN_BYTES = 100 * 1024 * 1024
FISH_URL = "https://api.fish.audio/v1/tts"
MOD_FILE = "zz_fishvoice_core.rpy"
CONFIG_FILE = "zz_fishvoice_config.json"
MODELS = ["s2.1-pro-free", "s2.1-pro"]
CHARACTERS = ["monika", "natsuki", "sayori", "yuri"]
DEFAULT_VOICES = {
    "yuri": "b52365ac932744fc96296fd5832b502a",
    "natsuki": "4bf602c120db40799d63252f015edd65",
    "sayori": "ee58c915e8c34f0da1f801b33bcad66e",
    "monika": "8ef23519b6314cf984fe494ba6bb182d",
}
DEFAULT_VOLUME = {"yuri": 1.10, "natsuki": 2.00, "sayori": 1.30, "monika": 0.70}  # 110%, 200%, 130%, 70%
DEFAULT_EMOTION = {"yuri": "shy", "natsuki": "angry", "sayori": "happy", "monika": "confident"}
EMOTIONS = ["calm", "happy", "excited", "curious", "confident", "sad", "shy", "determined", "nervous", "angry"]
PREVIEW_LINES = {
    "monika": "Hey, it's me. Ready to talk?",
    "natsuki": "Hmph! Don't get the wrong idea, okay?",
    "sayori": "Hiii! Want to hear something fun?",
    "yuri": "Oh... I hope I'm not interrupting.",
}
NAMES = {"monika": "Monika", "natsuki": "Natsuki", "sayori": "Sayori", "yuri": "Yuri"}

# Window and layout (fixed size, drawn on one canvas)
W, H = 1100, 720
HEAD_H = 72
SPR_X, SPR_Y, SPR_W, SPR_H = 24, 88, 320, 608
SPR_CX = SPR_X + SPR_W // 2
RIGHT_X, RIGHT_W = 368, 708
CONTENT_TOP = 96
STATUS_Y = 676
CARD_W, CARD_H = 344, 262
CARD_POS = {"monika": (368, 96), "natsuki": (728, 96), "sayori": (368, 374), "yuri": (728, 374)}

# Cyberpunk palette. Each girl keeps her own neon.
PAL = {
    "bg": "#FFF1F7", "panel": "#FFFFFF", "panel2": "#FFE4F1", "edge": "#F2C9DE",
    "text": "#4A2C5A", "ink": "#4A2C5A", "muted": "#8E7A9E", "accent": "#FF6FA5", "cyan": "#7DB8F5",
    "ok": "#3FBF7F", "warn": "#F5A623", "error": "#FF5C7A",
    "monika": "#6FD79A", "natsuki": "#FF7FAF", "sayori": "#7DB8F5", "yuri": "#B08CF5",
}

F_TITLE = ("Segoe UI Black", 22)
F_HEAD = ("Segoe UI Black", 16)
F_NAME = ("Segoe UI Black", 12)
F_NAV = ("Segoe UI Semibold", 11)
F_BODY = ("Segoe UI", 10)
F_SMALL = ("Segoe UI", 9)
F_BTN = ("Segoe UI Semibold", 9)
F_LABEL = ("Consolas", 8)
F_MONO = ("Consolas", 9)

BOOT_LINES = [
    "> linking fish audio ........ ok",
    "> loading four voice slots .. ok",
    "> checking your game",
    "> systems online",
]
LAUNCH_LINES = [
    "> loading her voice clips",
    "> syncing the mod",
    "> starting DDLC",
]
PAGE_HINTS = {
    "station": "Four steps, top to bottom. Then launch.",
    "voices": "Tune her voice, then tap listen to hear it.",
    "settings": "Saved to AppData. Press save after you change things.",
}


# ---------- settings (kept in AppData, never in the game folder) ----------

def app_data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, APP_NAME)
    os.makedirs(folder, exist_ok=True)
    return folder


def settings_path():
    return os.path.join(app_data_dir(), "launcher.json")


def load_settings():
    try:
        with open(settings_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_settings(data):
    tmp = settings_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, settings_path())


def launcher_log_path():
    return os.path.join(app_data_dir(), "launcher.log")


SECRETS = []  # API keys, hidden from every log line and bug report


def log(level, msg):
    """level is INFO (white), OK (green), WARN (yellow) or ERROR (red)."""
    line = "%s [%s] %s" % (time.strftime("%H:%M:%S"), level, msg)
    line = redact(line, SECRETS)
    try:
        with open(launcher_log_path(), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
    if sys.stdout is not None:
        try:
            print(line)
        except Exception:
            pass


def resource_dir():
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def bundled(*parts):
    return os.path.join(resource_dir(), *parts)


def short(text, n):
    text = text or ""
    return text if len(text) <= n else "..." + text[-(n - 3):]


# ---------- game detection ----------

def steam_path():
    if winreg is None:
        return None
    for root, sub in (
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
    ):
        try:
            with winreg.OpenKey(root, sub) as key:
                value, _ = winreg.QueryValueEx(key, "SteamPath")
                if value:
                    return value.replace("/", os.sep)
        except OSError:
            continue
    return None


def steam_libraries(root):
    folders = [root]
    vdf = os.path.join(root, "steamapps", "libraryfolders.vdf")
    if os.path.isfile(vdf):
        with open(vdf, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        folders += [m.replace("\\\\", "\\") for m in re.findall(r'"path"\s+"([^"]+)"', text)]
    seen, out = set(), []
    for folder in folders:
        key = os.path.normcase(os.path.normpath(folder))
        if key not in seen:
            seen.add(key)
            out.append(folder)
    return out


def find_game_via_steam():
    root = steam_path()
    if not root:
        return None
    for library in steam_libraries(root):
        candidate = os.path.join(library, "steamapps", "common", GAME_FOLDER_NAME, EXE_NAME)
        if valid_game_exe(candidate):
            return candidate
    return None


def valid_game_exe(path):
    if not (bool(path) and os.path.isfile(path)
            and os.path.basename(path).lower() == EXE_NAME.lower()
            and os.path.isfile(os.path.join(os.path.dirname(path), "game", "scripts.rpa"))):
        return False
    # DDLC+ is a Unity build with a DDLC_Data folder. Ren'Py mods can't run on it.
    return not os.path.isdir(os.path.join(os.path.dirname(path), "DDLC_Data"))


def find_game_via_itch():
    base = os.environ.get("APPDATA")
    if not base:
        return None
    candidate = os.path.join(base, "itch", "apps", GAME_FOLDER_NAME, EXE_NAME)
    return candidate if valid_game_exe(candidate) else None


def find_game_via_gog():
    bases = []
    for var in ("ProgramFiles(x86)", "ProgramFiles", "ProgramW6432"):
        if os.environ.get(var):
            bases.append(os.environ[var])
    bases += ["C:\\", "D:\\"]
    for base in bases:
        for parts in (("GOG Games",), ("GOG Galaxy", "Games")):
            candidate = os.path.join(base, *(parts + (GAME_FOLDER_NAME, EXE_NAME)))
            if valid_game_exe(candidate):
                return candidate
    return None


def find_game_anywhere():
    for label, finder in (("Steam", find_game_via_steam), ("itch.io", find_game_via_itch), ("GOG", find_game_via_gog)):
        try:
            found = finder()
        except Exception as e:
            log("WARN", "%s lookup failed: %r" % (label, e))
            continue
        if found:
            return label, found
    return None, None


def game_version(game_exe):
    size = os.path.getsize(os.path.join(os.path.dirname(game_exe), "game", "scripts.rpa"))
    label = "Blue Skies" if size >= BLUE_SKIES_MIN_BYTES else "Base game"
    return label, size


def mod_state(game_exe):
    """'install' if the mod is missing, 'update' if the installed copy differs, else 'current'."""
    dest = os.path.join(os.path.dirname(game_exe), "game", MOD_FILE)
    src = bundled("mod", MOD_FILE)
    if not os.path.isfile(dest):
        return "install"
    try:
        with open(dest, "rb") as a, open(src, "rb") as b:
            return "current" if a.read() == b.read() else "update"
    except OSError:
        return "update"


BAD_SPRITE_WORDS = ("bg", "gui", "icon", "button", "thumb", "logo")
SPRITE_DIR_NAME = "sprites"


def rpa_index(path):
    """Index of a Ren'Py RPA-3.0 archive: {name: (offset, length, prefix)}. Empty for other files."""
    with open(path, "rb") as f:
        header = f.readline().split()
        if not header or header[0] != b"RPA-3.0":
            return {}
        offset, key = int(header[1], 16), int(header[2], 16)
        f.seek(offset)
        index = pickle.loads(zlib.decompress(f.read()), encoding="bytes")
    out = {}
    for name, items in index.items():
        if isinstance(name, bytes):
            name = name.decode("utf-8", "replace")
        item = items[0]
        prefix = item[2] if len(item) > 2 else b""
        out[name] = (item[0] ^ key, item[1] ^ key, prefix)
    return out


def file_reader(path):
    def read():
        with open(path, "rb") as f:
            return f.read()
    return read


def rpa_reader(path, off, ln, prefix):
    def read():
        with open(path, "rb") as f:
            f.seek(off)
            return prefix + f.read(ln - len(prefix))
    return read


def is_sprite(data):
    """A character sprite is a tall PNG with a transparent background. Backgrounds and CGs are not."""
    try:
        img = Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception:
        return False
    w, h = img.size
    if h <= w or h > 1400:
        return False
    return img.getchannel("A").getextrema()[0] == 0


def sprite_bytes(game_exe, name, accept=None):
    """Her PNG bytes. Looks in %APPDATA%\\DokiDub\\sprites first, then loose files and .rpa archives in the game."""
    options = []
    sprite_dir = os.path.join(app_data_dir(), SPRITE_DIR_NAME)
    os.makedirs(sprite_dir, exist_ok=True)
    for f in os.listdir(sprite_dir):
        options.append((f, file_reader(os.path.join(sprite_dir, f)), 0))
    if game_exe:
        game_dir = os.path.join(os.path.dirname(game_exe), "game")
        for dirpath, dirnames, files in os.walk(game_dir):
            dirnames[:] = [d for d in dirnames if d.lower() not in ("cache", "saves", "lib", "renpy")]
            for f in files:
                low = f.lower()
                if low.endswith(".png") and name in low:
                    options.append((f, file_reader(os.path.join(dirpath, f)), 1))
                elif low.endswith(".rpa"):
                    archive = os.path.join(dirpath, f)
                    try:
                        index = rpa_index(archive)
                    except Exception as e:
                        log("WARN", "could not read %s: %r" % (f, e))
                        continue
                    for entry, (off, ln, prefix) in index.items():
                        if name in entry.lower().replace("\\", "/").split("/")[-1]:
                            options.append((entry, rpa_reader(archive, off, ln, prefix), 1))
    ranked = []
    for label, reader, group in options:
        base = label.lower().replace("\\", "/").split("/")[-1]
        if not base.endswith(".png") or name not in base or any(b in base for b in BAD_SPRITE_WORDS):
            continue
        ranked.append(((group, 0 if "1a" in base else 1, len(label), label), label, reader))
    ranked.sort(key=lambda r: r[0])
    for key, label, reader in ranked[:60]:
        data = reader()
        if accept is None or accept(data):
            log("OK", "%s sprite: %s" % (name, label))
            return data
    shown = ", ".join(label for _, label, _ in ranked[:8]) or "nothing matched the name"
    log("WARN", "no transparent portrait sprite for %s (%d candidates, first: %s)" % (name, len(ranked), shown))
    return None


# ---------- sounds (generated once) ----------

SOUND_RECIPES = {
    "click": ([880], 40, 0.25),
    "confirm": ([660, 880, 1320], 180, 0.3),
    "error": ([220, 180], 260, 0.3),
    "launch": ([523, 659, 784, 1046], 420, 0.3),
    "tray": ([784, 523], 150, 0.25),
    "hello": ([523, 784, 1046], 300, 0.25),
}
SFX_DIR = None


def ensure_sounds():
    folder = os.path.join(app_data_dir(), "sfx")
    os.makedirs(folder, exist_ok=True)
    rate = 22050
    for name, (freqs, ms, vol) in SOUND_RECIPES.items():
        path = os.path.join(folder, name + ".wav")
        if os.path.isfile(path):
            continue
        n = int(rate * ms / 1000.0)
        frames = bytearray()
        for i in range(n):
            f = freqs[min(len(freqs) - 1, int(len(freqs) * i / float(n)))]
            env = min(1.0, i / (rate * 0.004)) * (1.0 - i / float(n))
            frames += struct.pack("<h", int(32767 * vol * env * math.sin(2 * math.pi * f * i / rate)))
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(frames))
    return folder


def play_sound(name):
    if winsound is None or SFX_DIR is None:
        return
    path = os.path.join(SFX_DIR, name + ".wav")
    if os.path.isfile(path):
        try:
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
        except RuntimeError:
            pass


# ---------- log reading and the console window ----------

class LogTail:
    """Reads new lines from a growing log file. path_fn returns the current path (or None)."""

    def __init__(self, path_fn, tag, tail_bytes=20000):
        self.path_fn = path_fn
        self.tag = tag
        self.tail_bytes = tail_bytes
        self.offset = None
        self.partial = ""

    def read_new(self):
        path = self.path_fn()
        if not path or not os.path.isfile(path):
            return []
        size = os.path.getsize(path)
        skip_first = False
        if self.offset is None:
            self.offset = max(0, size - self.tail_bytes)
            skip_first = self.offset > 0
        elif size < self.offset:
            self.offset = 0
            self.partial = ""
        if size <= self.offset:
            return []
        with open(path, "rb") as f:
            f.seek(self.offset)
            data = f.read()
            self.offset = f.tell()
        text = self.partial + data.decode("utf-8", "replace")
        parts = text.split("\n")
        self.partial = parts.pop()
        if skip_first and parts:
            parts = parts[1:]
        return [p.rstrip("\r") for p in parts if p.strip()]


class ConsoleWindow(tk.Toplevel):
    COLORS = {"INFO": "#E8E8E8", "OK": "#5CFF8A", "WARN": "#FFD54A", "ERROR": "#FF5555"}
    MAX_LINES = 2000

    def __init__(self, master, game_log_path):
        super().__init__(master)
        self.master_app = master
        self.title("DokiDub Console")
        self.configure(bg=PAL["bg"])
        self.geometry("760x480+%d+%d" % (master.winfo_x() + master.winfo_width() + 14, master.winfo_y()))
        self.text = tk.Text(self, bg="#FFFFFF", fg="#E8E8E8", insertbackground="#E8E8E8",
                            font=("Consolas", 10), wrap="word", relief="flat", borderwidth=12)
        self.text.pack(fill="both", expand=True)
        for level, color in self.COLORS.items():
            self.text.tag_configure(level, foreground=color)
        self.text.insert("end", "DokiDub console.  white = normal   green = working   "
                                "yellow = warning   red = error\n\n", "INFO")
        self.tails = [LogTail(launcher_log_path, "LAUNCHER"), LogTail(game_log_path, "GAME")]
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.poll()

    def close(self):
        self.master_app.console = None
        self.destroy()

    def add(self, tag, line):
        m = re.search(r"\[(INFO|OK|WARN|ERROR)\]", line)
        level = m.group(1) if m else "INFO"
        at_bottom = self.text.yview()[1] > 0.98
        self.text.insert("end", "[%s] %s\n" % (tag, line), level)
        lines = int(self.text.index("end-1c").split(".")[0])
        if lines > self.MAX_LINES:
            self.text.delete("1.0", "%d.0" % (lines - self.MAX_LINES))
        if at_bottom:
            self.text.see("end")

    def poll(self):
        try:
            for tail in self.tails:
                for line in tail.read_new():
                    self.add(tail.tag, line)
        except Exception as e:
            self.add("LAUNCHER", "[ERROR] console read failed: %r" % (e,))
        self.after(300, self.poll)


# ---------- Fish Audio and WAV helpers ----------

def game_running():
    """True/False if DDLC.exe is running, None if the check itself failed."""
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq %s" % EXE_NAME, "/NH"],
                             capture_output=True, text=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except Exception as e:
        log("WARN", "could not check for the game process: %r" % (e,))
        return None
    return EXE_NAME.lower() in out.lower()


def redact(text, secrets):
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[key hidden]")
    return text


def human_size(n):
    size = float(n)
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return "%.0f %s" % (size, unit)
        size /= 1024.0
    return "%.1f GB" % size


def folder_bytes(folder):
    total = 0
    if folder and os.path.isdir(folder):
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                try:
                    total += os.path.getsize(path)
                except OSError:
                    pass
    return total


def clear_clips(folder):
    removed = 0
    if folder and os.path.isdir(folder):
        for name in os.listdir(folder):
            if name.endswith((".wav", ".part")):
                try:
                    os.remove(os.path.join(folder, name))
                    removed += 1
                except OSError:
                    pass
    return removed


def parse_pronounce(text):
    """'Doki=Dokey, Sayori=Sigh-or-ee' -> {'Doki': 'Dokey', 'Sayori': 'Sigh-or-ee'}"""
    out = {}
    for part in (text or "").split(","):
        if "=" in part:
            word, sound = part.split("=", 1)
            word, sound = word.strip(), sound.strip()
            if word and sound:
                out[word] = sound
    return out


def version_tuple(text):
    return tuple(int(p) for p in re.findall(r"\d+", text or "")[:3])


def fetch_latest_release():
    """Returns (tag, download_url) for the newest GitHub release, or (None, None)."""
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/releases/latest" % UPDATE_REPO,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "DokiDub/%s" % VERSION})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read().decode("utf-8"))
    tag = str(data.get("tag_name", "")).lstrip("v")
    url = None
    for asset in data.get("assets", []):
        if asset.get("name") == UPDATE_ASSET:
            url = asset.get("browser_download_url")
    return tag or None, url


def download_update(url, progress=None):
    folder = os.path.join(app_data_dir(), "update")
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, UPDATE_ASSET)
    req = urllib.request.Request(url, headers={"User-Agent": "DokiDub/%s" % VERSION})
    with urllib.request.urlopen(req, timeout=180) as r, open(dest + ".part", "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(64 * 1024)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(min(1.0, done / float(total)))
    os.replace(dest + ".part", dest)
    return dest


def fix_wav(data):
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return data
    pos = 12
    while pos + 8 <= len(data):
        cid = data[pos:pos + 4]
        size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        if cid == b"data":
            real = len(data) - (pos + 8)
            fixed = data[:pos + 4] + struct.pack("<I", real) + data[pos + 8:]
            return fixed[:4] + struct.pack("<I", len(fixed) - 8) + fixed[8:]
        pos += 8 + size + (size & 1)
    return data


def scale_wav(data, gain):
    """Scale 16-bit PCM loudness. 1.0 = unchanged."""
    if abs(gain - 1.0) < 0.01 or data[:4] != b"RIFF":
        return data
    pos, bits = 12, None
    while pos + 8 <= len(data):
        cid = data[pos:pos + 4]
        size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        if cid == b"fmt ":
            bits = struct.unpack("<H", data[pos + 22:pos + 24])[0]
        if cid == b"data":
            if bits != 16:
                return data
            body = data[pos + 8:pos + 8 + (len(data) - pos - 8) // 2 * 2]
            samples = array(str("h"))
            samples.frombytes(body)
            for i in range(len(samples)):
                v = int(samples[i] * gain)
                samples[i] = 32767 if v > 32767 else (-32768 if v < -32768 else v)
            return data[:pos + 8] + samples.tobytes() + data[pos + 8 + len(body):]
        pos += 8 + size + (size & 1)
    return data


def fish_speak(api_key, model, voice, text):
    body = json.dumps({"text": text, "reference_id": voice, "format": "wav"}).encode("utf-8")
    req = urllib.request.Request(FISH_URL, data=body, headers={
        "Authorization": "Bearer " + api_key,
        "Content-Type": "application/json",
        "model": model,
    })
    with urllib.request.urlopen(req, timeout=60) as resp:
        return fix_wav(resp.read())


def lerp_hex(a, b, t):
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(int(ca[i] * (1 - t) + cb[i] * t) for i in range(3))


def mix(a, b, t):
    return lerp_hex(a, b, max(0.0, min(1.0, t)))


def chamfer(x, y, w, h, c=10):
    """Points of a rectangle with cut corners: the cyberpunk panel shape."""
    return [x + c, y, x + w - c, y, x + w, y + c, x + w, y + h - c,
            x + w - c, y + h, x + c, y + h, x, y + h - c, x, y + c]


# ---------- clickable widgets (drawn on the canvas, hit-tested by the app) ----------

class Widget:
    def __init__(self, app, x, y, w, h):
        self.app, self.x, self.y, self.w, self.h = app, x, y, w, h
        self.hover = False

    def inside(self, px, py):
        return self.x <= px < self.x + self.w and self.y <= py < self.y + self.h

    def draw(self):
        pass

    def click(self, px, py):
        pass


class Btn(Widget):
    def __init__(self, app, x, y, w, h, label, cmd, color=None, style="ghost", enabled=True):
        super().__init__(app, x, y, w, h)
        self.label = label
        self.cmd = cmd
        self.color = color or PAL["accent"]
        self.style = style
        self.enabled = enabled

    def draw(self):
        hov = self.hover and self.enabled
        col = self.color if self.enabled else PAL["edge"]
        if self.style == "solid":
            fill = mix(col, "#FFFFFF", 0.25) if hov else col
            outline, fg = fill, PAL["ink"]
            if not self.enabled:
                fill, outline, fg = PAL["edge"], PAL["edge"], PAL["muted"]
        elif self.style == "danger":
            fill = mix(PAL["panel2"], PAL["error"], 0.35 if hov else 0.12)
            outline, fg = PAL["error"], PAL["text"]
        else:
            fill = mix(PAL["panel2"], col, 0.25 if hov else 0.0)
            outline = col if self.enabled else PAL["edge"]
            fg = col if self.enabled else PAL["muted"]
        self.app.draw_poly(self.x, self.y, self.w, self.h, fill, outline, 2 if hov else 1, c=8)
        self.app.draw_text(self.x + self.w / 2.0, self.y + self.h / 2.0, self.label.upper(),
                           F_BTN, fg, anchor="center")

    def click(self, px, py):
        if self.enabled and self.cmd:
            self.cmd()


class Toggle(Widget):
    def __init__(self, app, x, y, var, color):
        super().__init__(app, x, y, 56, 24)
        self.var = var
        self.color = color

    def draw(self):
        on = bool(self.var.get())
        pos = self.app.toggle_pos.get(str(self.var), 1.0 if on else 0.0)
        track = mix(PAL["panel2"], self.color, 0.55) if on else PAL["panel2"]
        self.app.draw_poly(self.x, self.y, self.w, self.h, track, self.color if on else PAL["edge"], 1, c=6)
        kx = self.x + 4 + (self.w - 8 - 16) * pos
        self.app.cv.create_oval(kx, self.y + 4, kx + 16, self.y + 20,
                                fill=PAL["text"] if on else PAL["muted"], outline="", tags="ui")

    def click(self, px, py):
        self.var.set(not bool(self.var.get()))
        play_sound("click")
        self.app.animate_toggle(self.var)


class Slider(Widget):
    """Volume slider, 0% to 200%. The app handles dragging."""

    def __init__(self, app, x, y, w, var, color):
        super().__init__(app, x, y, w, 20)
        self.var = var
        self.color = color

    def draw(self):
        cy = self.y + 10
        p = max(0.0, min(1.0, float(self.var.get()) / 2.0))
        cv = self.app.cv
        cv.create_rectangle(self.x, cy - 3, self.x + self.w, cy + 3, fill=PAL["edge"], outline="", tags="ui")
        cv.create_rectangle(self.x, cy - 3, self.x + self.w * p, cy + 3, fill=self.color, outline="", tags="ui")
        kx = self.x + self.w * p
        r = 8 if self.hover else 6
        cv.create_oval(kx - r, cy - r, kx + r, cy + r, fill=PAL["text"], outline=self.color, width=2, tags="ui")

    def set_from(self, px):
        p = max(0.0, min(1.0, (px - self.x) / float(self.w)))
        self.var.set(round(p * 2.0, 2))


class Selector(Widget):
    """Cycles through a list of values. Click the left half to go back, the right half to go on."""

    def __init__(self, app, x, y, w, h, var, values, color):
        super().__init__(app, x, y, w, h)
        self.var = var
        self.values = values
        self.color = color

    def draw(self):
        hov = self.hover
        self.app.draw_poly(self.x, self.y, self.w, self.h, PAL["panel2"],
                           self.color if hov else PAL["edge"], 2 if hov else 1, c=7)
        cy = self.y + self.h / 2.0
        self.app.draw_text(self.x + self.w / 2.0, cy, str(self.var.get()).upper(), F_BTN, PAL["text"], anchor="center")
        self.app.draw_text(self.x + 12, cy, "<", F_BTN, self.color, anchor="center")
        self.app.draw_text(self.x + self.w - 12, cy, ">", F_BTN, self.color, anchor="center")

    def click(self, px, py):
        cur = self.var.get()
        i = self.values.index(cur) if cur in self.values else 0
        i = i - 1 if px < self.x + self.w / 2.0 else i + 1
        self.var.set(self.values[i % len(self.values)])
        play_sound("click")


class Nav(Widget):
    """Header tab. The open one gets a pulsing underline."""

    def __init__(self, app, x, y, w, h, label, page):
        super().__init__(app, x, y, w, h)
        self.label = label
        self.page = page

    def draw(self):
        app = self.app
        active = app.page == self.page
        if active or self.hover:
            app.draw_poly(self.x, self.y, self.w, self.h, PAL["panel2"] if active else PAL["panel"],
                          PAL["edge"], 1, c=10)
        if active:
            bar = app.cv.create_rectangle(self.x + 12, self.y + self.h - 4, self.x + self.w - 12, self.y + self.h,
                                          fill=PAL["accent"], outline="", tags="ui")
            app.pulse(bar, PAL["accent"], PAL["cyan"], "fill")
        fg = PAL["text"] if (active or self.hover) else PAL["muted"]
        app.draw_text(self.x + self.w / 2.0, self.y + self.h / 2.0, self.label, F_NAV, fg, anchor="center")

    def click(self, px, py):
        self.app.go(self.page)


class SpriteHit(Widget):
    """Tapping her picture plays her voice."""

    def click(self, px, py):
        self.app.preview(self.app.sprite_girl)


# ---------- the app ----------

def notch(x, y, w, h, c=12):
    """Ticket-style panel: top-right and bottom-left corners are cut, the rest is square."""
    return [x, y, x + w - c, y, x + w, y + c, x + w, y + h, x + c, y + h, x, y + h - c]


class DokiDub(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("DokiDub Launcher")
        self.geometry("%dx%d" % (W, H))
        self.resizable(False, False)
        self.configure(bg=PAL["bg"])
        self.attributes("-alpha", 0.0)

        self.events = queue.Queue()
        self.tray_icon = None
        self.console = None
        self.drag = None
        self.mouse = (-1, -1)
        self.hover_key = None
        self.page = "station"
        self.pulses = []
        self.pulses_static = []
        self.toggle_pos = {}
        self.overlay_active = False
        self.t = 0.0
        self.sweep_y = 0
        self.glitch_frames = 0
        self.next_glitch = time.time() + 3.0
        self.bubble_target = ""
        self.bubble_idx = 0
        self.sprite_girl = "monika"
        self.sprite_imgs = {}
        self.sprite_src = None
        self.entries = []
        self.widgets = []
        self.game_ok = False
        self.game_info = None
        self.mod = None
        self.status_msg = ""

        self.settings = load_settings()
        self.game_exe = self.settings.get("game_exe", "")
        self.cache_dir = self.settings.get("cache_dir", "")
        self.hide_on_launch = tk.BooleanVar(value=self.settings.get("hide_on_launch", True))
        self.open_console = tk.BooleanVar(value=self.settings.get("open_console", False))
        self.model_var = tk.StringVar(value=self.settings.get("model", MODELS[0]))
        self.key_var = tk.StringVar(value=self.settings.get("api_key", ""))
        self.master_var = tk.DoubleVar(value=float(self.settings.get("master", 1.0)))
        self.mute_var = tk.BooleanVar(value=bool(self.settings.get("muted", False)))
        self.sanitize_var = tk.BooleanVar(value=bool(self.settings.get("sanitize", True)))
        self.pron_var = tk.StringVar(value=self.settings.get("pronounce_text", ""))
        self.cache_bytes = 0
        self._save_job = None
        self.update_tag = None
        self.update_url = None
        self.update_busy = False
        self.update_stage = None
        self.update_progress = 0.0
        SECRETS[:] = [self.key_var.get().strip()]
        for var in (self.master_var, self.mute_var, self.sanitize_var, self.pron_var):
            var.trace_add("write", self.schedule_save)
        self.key_hidden = True
        saved = self.settings.get("characters", {})
        self.chars = {}
        for name in CHARACTERS:
            cfg = saved.get(name, {})
            self.chars[name] = {
                "voice": tk.StringVar(value=cfg.get("voice", DEFAULT_VOICES[name])),
                "enabled": tk.BooleanVar(value=cfg.get("enabled", True)),
                "emotion": tk.StringVar(value=cfg.get("emotion", DEFAULT_EMOTION[name])),
                "volume": tk.DoubleVar(value=cfg.get("volume", DEFAULT_VOLUME[name])),
                "text": tk.StringVar(value=""),
            }

        self.cv = tk.Canvas(self, width=W, height=H, bg=PAL["bg"], highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.build_static()
        self.bind_events()
        self.refresh_all()
        self.after(16, self.fade_in)
        self.after(33, self.tick)
        self.after(100, self.poll_events)
        self.after(250, self.set_icon)
        self.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.after(400, lambda: play_sound("hello"))
        self.after(4000, lambda: self.check_updates(manual=False))
        self.overlay("DOKIDUB", BOOT_LINES, 2.2, done=self.intro_done)
        log("INFO", "DokiDub launcher %s started" % VERSION)
        if self.open_console.get():
            self.after(1600, self.toggle_console)

    def report_callback_exception(self, exc, val, tb):
        log("ERROR", "".join(traceback.format_exception(exc, val, tb)).strip())
        play_sound("error")
        self.say("Something went wrong. Check the console for details.")

    def set_icon(self):
        if os.path.isfile(bundled("DokiDub.ico")):
            try:
                self.iconbitmap(bundled("DokiDub.ico"))
            except tk.TclError:
                pass

    def fade_in(self):
        a = float(self.attributes("-alpha"))
        if a < 1.0:
            self.attributes("-alpha", min(1.0, a + 0.08))
            self.after(16, self.fade_in)

    def bind_events(self):
        cv = self.cv
        cv.bind("<Motion>", self.on_motion)
        cv.bind("<B1-Motion>", self.on_motion)
        cv.bind("<ButtonPress-1>", self.on_press)
        cv.bind("<ButtonRelease-1>", self.on_release)
        cv.bind("<Leave>", self.on_leave)

    # -- static backdrop: drawn once, animated in tick() --

    def build_static(self):
        cv = self.cv
        cv.create_rectangle(0, 0, W, H, fill=PAL["bg"], outline="", tags="static")
        for x in range(0, W, 60):
            cv.create_line(x, 0, x, H, fill="#FFE6F1", tags="static")
        for y in range(0, H, 60):
            cv.create_line(0, y, W, y, fill="#FFE6F1", tags="static")
        self.stars = []
        colors = [PAL["accent"], PAL["cyan"], PAL["monika"], PAL["natsuki"], PAL["sayori"], PAL["yuri"]]
        for _ in range(40):
            x, y, s = random.uniform(0, W), random.uniform(0, H), random.choice([2, 3, 4])
            item = cv.create_text(x, y, text="+", font=("Segoe UI", 8 + s), fill=random.choice(colors),
                                  tags="static")
            self.stars.append([item, x, y, random.uniform(0.2, 0.7)])
        self.sweep = cv.create_rectangle(0, -60, W, 0, fill="#FFFFFF", outline="",
                                         stipple="gray25", tags="static")

        # header with the title and a glitch ghost
        cv.create_rectangle(0, 0, W, HEAD_H, fill=PAL["panel"], outline="", tags="static")
        line = cv.create_rectangle(0, HEAD_H - 3, W, HEAD_H, fill=PAL["accent"], outline="", tags="static")
        self.pulses_static.append((line, PAL["accent"], PAL["cyan"], "fill"))
        self.title_ghost1 = cv.create_text(24, 10, text="DOKIDUB", font=F_TITLE, fill=PAL["cyan"],
                                           anchor="nw", state="hidden", tags="static")
        self.title_ghost2 = cv.create_text(24, 10, text="DOKIDUB", font=F_TITLE, fill=PAL["accent"],
                                           anchor="nw", state="hidden", tags="static")
        cv.create_text(24, 10, text="DOKIDUB", font=F_TITLE, fill=PAL["text"], anchor="nw", tags="static")
        cv.create_text(26, 46, text="fish audio voice mod  //  v%s" % VERSION, font=F_LABEL,
                       fill=PAL["muted"], anchor="nw", tags="static")

        # left stage: the speech bubble and her picture
        self.stage = cv.create_polygon(notch(SPR_X, SPR_Y, SPR_W, SPR_H, 18), fill=PAL["panel"],
                                       outline=PAL["monika"], width=2, tags="static")
        self.bubble = cv.create_polygon(notch(SPR_X + 16, SPR_Y + 16, SPR_W - 32, 118, 12),
                                        fill=PAL["panel2"], outline=PAL["edge"], width=1, tags="static")
        cv.create_polygon(SPR_X + 52, SPR_Y + 134, SPR_X + 74, SPR_Y + 134, SPR_X + 58, SPR_Y + 152,
                          fill=PAL["panel2"], outline="", tags="static")
        self.bubble_text_id = cv.create_text(SPR_X + 34, SPR_Y + 48, text="", font=F_BODY, fill=PAL["text"],
                                             anchor="nw", width=SPR_W - 68, tags="static")
        self.sprite_item = cv.create_image(SPR_CX, 244, anchor="n", state="hidden", tags="static")
        self.fb_ring = cv.create_arc(SPR_CX - 96, 314, SPR_CX + 96, 506, start=0, extent=260,
                                     style="arc", outline=PAL["monika"], width=3, tags="static")
        self.fb_ring2 = cv.create_arc(SPR_CX - 74, 336, SPR_CX + 74, 484, start=180, extent=110,
                                      style="arc", outline=PAL["cyan"], width=2, tags="static")
        self.fb_items = [self.fb_ring, self.fb_ring2]

        # text entries: real Tk entries placed on the canvas, shown only on their page
        self.key_entry = self.make_entry(self.key_var, "settings", RIGHT_X + 150, 154, 300, 28,
                                         PAL["cyan"], show="*")
        self.make_entry(self.pron_var, "settings", RIGHT_X + 150, 556, RIGHT_W - 166, 24, PAL["cyan"])
        for name in CHARACTERS:
            cx, cy = CARD_POS[name]
            self.make_entry(self.chars[name]["voice"], "voices", cx + 16, cy + 68, CARD_W - 32, 26, PAL[name])
            self.make_entry(self.chars[name]["text"], "voices", cx + 16, cy + 226, CARD_W - 32, 24, PAL[name])

    def make_entry(self, var, page, x, y, w, h, color, show=""):
        e = tk.Entry(self.cv, textvariable=var, font=F_MONO, bg=PAL["panel2"], fg=PAL["text"],
                     insertbackground=PAL["text"], relief="flat", bd=0, highlightthickness=1,
                     highlightbackground=PAL["edge"], highlightcolor=color, show=show)
        win = self.cv.create_window(x, y, anchor="nw", window=e, width=w, height=h,
                                    state="hidden", tags="static")
        self.entries.append((win, page))
        return e

    def update_entries(self):
        for win, page in self.entries:
            visible = (not self.overlay_active) and page == self.page
            self.cv.itemconfigure(win, state="normal" if visible else "hidden")

    # -- drawing helpers --

    def draw_poly(self, x, y, w, h, fill, outline="", width=1, c=12):
        return self.cv.create_polygon(notch(x, y, w, h, c), fill=fill, outline=outline,
                                      width=width, tags="ui")

    def draw_text(self, x, y, s, font, fill, anchor="nw", width=None):
        kw = {"width": width} if width else {}
        return self.cv.create_text(x, y, text=s, font=font, fill=fill, anchor=anchor, tags="ui", **kw)

    def pulse(self, item, a, b, opt):
        """Registers an item whose colour breathes between a and b."""
        self.pulses.append((item, a, b, opt))

    def add(self, widget):
        widget.hover = widget.inside(*self.mouse)
        widget.draw()
        self.widgets.append(widget)
        return widget

    def widget_at(self, x, y):
        for w in reversed(self.widgets):
            if w.inside(x, y):
                return w
        return None

    def on_motion(self, e):
        self.mouse = (e.x, e.y)
        if self.drag is not None:
            self.drag.set_from(e.x)
            self.redraw()
            return
        w = self.widget_at(e.x, e.y)
        key = (w.x, w.y, w.w, w.h, type(w).__name__) if w else None
        if key != self.hover_key:
            self.hover_key = key
            self.redraw()

    def on_press(self, e):
        if self.overlay_active:
            return
        w = self.widget_at(e.x, e.y)
        if w is None:
            return
        if isinstance(w, Slider):
            self.drag = w
            w.set_from(e.x)
            self.redraw()
            return
        w.click(e.x, e.y)

    def on_release(self, e):
        self.drag = None

    def on_leave(self, e):
        self.mouse = (-1, -1)
        self.hover_key = None
        self.redraw()

    # -- redraw: everything interactive is rebuilt on each change --

    def redraw(self):
        cv = self.cv
        cv.delete("ui")
        self.widgets = []
        self.pulses = []
        self.draw_header()
        {"station": self.page_station, "voices": self.page_voices,
         "settings": self.page_settings}[self.page]()
        self.draw_stage_controls()
        self.draw_text(RIGHT_X, STATUS_Y, self.status_msg, F_SMALL, PAL["ink"])
        self.update_entries()
        cv.configure(cursor="hand2" if any(w.hover for w in self.widgets) else "")

    def draw_header(self):
        tabs = [("STATION", "station"), ("VOICES", "voices"), ("SETTINGS", "settings")]
        for i, (label, page) in enumerate(tabs):
            self.add(Nav(self, 300 + i * 138, 18, 128, 36, label, page))
        self.add(Btn(self, 726, 18, 92, 36, "console", self.toggle_console, PAL["cyan"]))
        self.add(Btn(self, 826, 18, 84, 36, "tray", self.hide_to_tray, PAL["accent"]))
        glow = self.draw_poly(916, 12, 160, 48, "", PAL["accent"], 2, c=14)
        self.pulse(glow, PAL["accent"], PAL["cyan"], "outline")
        self.add(Btn(self, 920, 16, 152, 40, "launch game", self.launch, PAL["accent"], "solid"))

    # -- pages: four tiles on station, cards on voices, rows on settings --

    def page_station(self):
        if self.game_ok:
            game = ("GAME", "FOUND", PAL["ok"], "%s  //  %s" % (self.game_info[0], short(self.game_exe, 46)),
                    "change", self.choose_exe, True)
        else:
            game = ("GAME", "MISSING", PAL["warn"],
                    "Not found yet. Let me look through Steam, or pick DDLC.exe yourself.",
                    "find", self.find_game, True)
        if not self.game_ok:
            mod = ("MOD", "WAITING", PAL["muted"], "Needs the game first.", "install", None, False)
        elif self.mod == "install":
            mod = ("MOD", "NOT INSTALLED", PAL["warn"], "Put the voice mod into the game folder.",
                   "install", self.install, True)
        elif self.mod == "update":
            mod = ("MOD", "UPDATE", PAL["warn"], "A newer mod is ready to go in.", "update", self.install, True)
        else:
            mod = ("MOD", "READY", PAL["ok"], "Installed and up to date.", "reinstall", self.install, True)
        has_key = bool(self.key_var.get().strip())
        key = ("API KEY", "READY" if has_key else "MISSING", PAL["ok"] if has_key else PAL["warn"],
               "Your own Fish Audio key. It stays on this PC, in AppData.",
               "settings", lambda: self.go("settings"), True)
        voiced = [n for n in CHARACTERS if self.chars[n]["enabled"].get() and self.chars[n]["voice"].get().strip()]
        voices = ("VOICES", "%d / 4 VOICED" % len(voiced), PAL["ok"] if voiced else PAL["warn"],
                  "Paste a voice ID for each girl. Tap listen to test one.",
                  "tune", lambda: self.go("voices"), True)
        steps = [game, mod, key, voices]
        for i, (title, tag, tcol, desc, btn, cmd, enabled) in enumerate(steps):
            x = RIGHT_X + (i % 2) * 360
            y = CONTENT_TOP + (i // 2) * 196
            self.draw_poly(x, y, 344, 180, PAL["panel"], tcol, 2, c=16)
            self.draw_text(x + 18, y + 14, "%02d" % (i + 1), F_HEAD, tcol)
            self.draw_text(x + 326, y + 20, tag, F_BTN, tcol, anchor="ne")
            self.draw_text(x + 18, y + 58, title, F_NAME, PAL["text"])
            self.draw_text(x + 18, y + 84, desc, F_SMALL, PAL["muted"], width=308)
            self.add(Btn(self, x + 344 - 18 - 120, y + 180 - 44, 120, 28, btn, cmd, PAL["cyan"], "ghost", enabled))
        ready = sum(1 for s in steps if s[2] == PAL["ok"])
        self.draw_text(RIGHT_X, 486, "%d OF 4 READY" % ready, F_LABEL, PAL["muted"])
        for i in range(4):
            x = RIGHT_X + i * 180
            self.cv.create_rectangle(x, 506, x + 168, 516, fill=PAL["ok"] if i < ready else PAL["edge"],
                                     outline="", tags="ui")
        if self.update_tag:
            x, y = RIGHT_X, 552
            self.draw_poly(x, y, RIGHT_W, 80, PAL["panel2"], PAL["accent"], 2, c=16)
            if self.update_stage == "downloading":
                pct = int(round(self.update_progress * 100))
                self.draw_text(x + 18, y + 12, "DOWNLOADING %s" % self.update_tag, F_NAME, PAL["accent"])
                self.draw_text(x + RIGHT_W - 18, y + 14, "%d%%" % pct, F_BTN, PAL["text"], anchor="ne")
                bx, by, bw = x + 18, y + 50, RIGHT_W - 36
                self.cv.create_rectangle(bx, by, bx + bw, by + 14, fill=PAL["edge"], outline="", tags="ui")
                self.cv.create_rectangle(bx, by, bx + bw * max(0.0, min(1.0, self.update_progress)), by + 14,
                                         fill=PAL["accent"], outline="", tags="ui")
            elif self.update_stage == "installing":
                self.draw_text(x + 18, y + 12, "INSTALLING %s" % self.update_tag, F_NAME, PAL["accent"])
                self.draw_text(x + 18, y + 46, "DokiDub will close and reopen by itself. Your settings are kept.",
                               F_SMALL, PAL["text"], width=RIGHT_W - 36)
            else:
                self.draw_text(x + 18, y + 14, "NEW LAUNCHER AVAILABLE", F_NAME, PAL["accent"])
                self.draw_text(x + 18, y + 46, "Version %s is ready. Your settings and voices are kept." % self.update_tag,
                               F_SMALL, PAL["text"], width=500)
                self.add(Btn(self, x + RIGHT_W - 18 - 150, y + 22, 150, 36, "get %s" % self.update_tag,
                             self.apply_update, PAL["accent"], "solid", enabled=not self.update_busy))

    def page_voices(self):
        for name in CHARACTERS:
            cx, cy = CARD_POS[name]
            self.draw_card(name, cx, cy)
        self.add(Btn(self, RIGHT_X + RIGHT_W - 170, 644, 170, 28, "save voices", self.save_voices,
                     PAL["accent"], "solid"))

    def save_voices(self):
        self.save_all(quiet=True)
        self.say("Voices saved.", "confirm")

    def draw_card(self, name, cx, cy):
        c = self.chars[name]
        col = PAL[name]
        w = CARD_W
        self.draw_poly(cx, cy, w, CARD_H, PAL["panel"], col, 2, c=16)
        self.draw_text(cx + 18, cy + 16, NAMES[name].upper(), F_NAME, col)
        self.add(Toggle(self, cx + w - 74, cy + 14, c["enabled"], col))
        self.draw_text(cx + 18, cy + 52, "VOICE ID", F_LABEL, PAL["muted"])
        self.draw_text(cx + 18, cy + 104, "EMOTION", F_LABEL, PAL["muted"])
        self.add(Selector(self, cx + 16, cy + 118, 170, 28, c["emotion"], EMOTIONS, col))
        self.draw_text(cx + 18, cy + 158, "VOLUME", F_LABEL, PAL["muted"])
        self.add(Slider(self, cx + 16, cy + 178, 252, c["volume"], col))
        self.draw_text(cx + w - 16, cy + 188, "%d%%" % round(c["volume"].get() * 100), F_BTN,
                       PAL["text"], anchor="e")
        self.draw_text(cx + 18, cy + 206, "SAY (BLANK = DEFAULT)", F_LABEL, PAL["muted"])
        self.add(Btn(self, cx + w - 16 - 96, cy + 200, 96, 22, "listen",
                     lambda n=name: self.preview(n), col, "solid"))

    def setting_row(self, y, h, label):
        self.draw_poly(RIGHT_X, y, RIGHT_W, h, PAL["panel"], PAL["edge"], 1, c=12)
        if label:
            self.draw_text(RIGHT_X + 16, y + h / 2.0, label, F_LABEL, PAL["muted"], anchor="w")

    def page_settings(self):
        val = RIGHT_X + 150
        right = RIGHT_X + RIGHT_W
        btn_x = right - 16 - 116

        y = CONTENT_TOP
        self.setting_row(y, 44, "GAME")
        self.draw_text(val, y + 22, short(self.game_exe or "not found yet", 52), F_SMALL, PAL["text"], anchor="w")
        self.add(Btn(self, btn_x, y + 8, 116, 28, "change", self.choose_exe, PAL["cyan"]))

        y += 50
        self.setting_row(y, 44, "API KEY")
        self.add(Btn(self, btn_x, y + 8, 116, 28, "hide" if not self.key_hidden else "show",
                     self.toggle_key, PAL["cyan"]))

        y += 50
        self.setting_row(y, 44, "MODEL")
        self.add(Selector(self, val, y + 8, 180, 28, self.model_var, MODELS, PAL["cyan"]))

        y += 50
        self.setting_row(y, 44, "CACHE")
        if self.cache_dir:
            where = self.cache_dir
        elif self.game_ok:
            where = self.default_cache()
        else:
            where = "set after you choose the game"
        size = ("  (%s)" % human_size(self.cache_bytes)) if self.game_ok else ""
        self.draw_text(val, y + 22, short(where, 30) + size, F_SMALL, PAL["text"], anchor="w")
        self.add(Btn(self, btn_x - 124, y + 8, 116, 28, "clear", self.clear_cache, style="danger",
                     enabled=self.game_ok))
        self.add(Btn(self, btn_x, y + 8, 116, 28, "change", self.choose_cache, PAL["cyan"]))

        y += 50
        self.setting_row(y, 44, "")
        self.draw_text(RIGHT_X + 16, y + 22, "hide to tray when the game starts", F_SMALL, PAL["text"], anchor="w")
        self.add(Toggle(self, right - 16 - 56, y + 10, self.hide_on_launch, PAL["accent"]))

        y += 50
        self.setting_row(y, 44, "")
        self.draw_text(RIGHT_X + 16, y + 22, "open console on start", F_SMALL, PAL["text"], anchor="w")
        self.add(Toggle(self, right - 16 - 56, y + 10, self.open_console, PAL["cyan"]))

        y += 50
        self.setting_row(y, 44, "MOD")
        if self.game_ok:
            state = {"install": "not installed", "update": "newer mod ready",
                     "current": "installed and up to date"}[self.mod]
        else:
            state = "needs the game first"
        self.draw_text(val, y + 22, state, F_SMALL, PAL["text"], anchor="w")
        self.add(Btn(self, btn_x, y + 8, 116, 28, "remove", self.remove, style="danger", enabled=self.game_ok))

        y += 50
        self.setting_row(y, 44, "VOLUME")
        self.add(Slider(self, val, y + 12, 200, self.master_var, PAL["accent"]))
        self.draw_text(val + 216, y + 22, "%d%%" % round(float(self.master_var.get()) * 100),
                       F_SMALL, PAL["text"], anchor="w")
        self.draw_text(right - 16 - 56 - 120, y + 22, "mute", F_SMALL, PAL["text"], anchor="w")
        self.add(Toggle(self, right - 16 - 56, y + 10, self.mute_var, PAL["accent"]))

        y += 50
        self.setting_row(y, 44, "")
        self.draw_text(RIGHT_X + 16, y + 22, "clean text for speech (stutters and ~)", F_SMALL,
                       PAL["text"], anchor="w")
        self.add(Toggle(self, right - 16 - 56, y + 10, self.sanitize_var, PAL["cyan"]))

        y += 50
        self.setting_row(y, 44, "PRONOUNCE")

        self.add(Btn(self, RIGHT_X, 604, 200, 38, "save settings", self.save_all, PAL["accent"], "solid"))
        self.add(Btn(self, RIGHT_X + 216, 604, 150, 38, "open logs", self.open_logs, PAL["cyan"]))
        self.add(Btn(self, RIGHT_X + 382, 604, 180, 38, "bug report", self.make_bug_report, PAL["cyan"]))
        if self.update_tag:
            self.add(Btn(self, RIGHT_X + 578, 604, 130, 38, "get %s" % self.update_tag, self.apply_update,
                         PAL["accent"], "solid"))
        else:
            self.add(Btn(self, RIGHT_X + 578, 604, 130, 38, "check updates", self.check_updates_clicked,
                         PAL["cyan"], enabled=not self.update_busy))
        self.draw_text(RIGHT_X, 652, "pronounce: Word=how it sounds, separated by commas   |   saved in %APPDATA%\\DokiDub",
                       F_LABEL, PAL["muted"])

    # -- the stage on the left --

    def draw_stage_controls(self):
        col = PAL[self.sprite_girl]
        self.add(Btn(self, SPR_X + 16, SPR_Y + SPR_H - 56, 40, 36, "<", lambda: self.cycle_girl(-1), col))
        self.add(Btn(self, SPR_X + SPR_W - 56, SPR_Y + SPR_H - 56, 40, 36, ">", lambda: self.cycle_girl(1), col))
        self.draw_text(SPR_CX, SPR_Y + SPR_H - 38, NAMES[self.sprite_girl].upper(), F_NAME, col, anchor="center")
        self.draw_text(SPR_X + 34, SPR_Y + 30, NAMES[self.sprite_girl].upper(), F_LABEL, col)
        self.add(SpriteHit(self, SPR_X + 16, 244, SPR_W - 32, 340))

    def cycle_girl(self, step):
        i = CHARACTERS.index(self.sprite_girl)
        self.show_girl(CHARACTERS[(i + step) % len(CHARACTERS)])

    def show_girl(self, name):
        self.sprite_girl = name
        self.update_sprite_panel()
        self.redraw()
        play_sound("click")

    def update_sprite_panel(self):
        cv = self.cv
        name = self.sprite_girl
        col = PAL[name]
        cv.itemconfigure(self.stage, outline=col)
        cv.itemconfigure(self.fb_ring, outline=col)
        img = self.sprite_imgs.get(name)
        if img is not None:
            cv.itemconfigure(self.sprite_item, image=img, state="normal")
        else:
            cv.itemconfigure(self.sprite_item, state="hidden")
        for item in self.fb_items:
            cv.itemconfigure(item, state="hidden" if img is not None else "normal")

    def reload_sprites(self):
        self.sprite_imgs = {}
        if Image is None:
            self.status_msg = "Pillow is missing, so sprites can't load."
            return
        found, missing = [], []
        for name in CHARACTERS:
            try:
                data = sprite_bytes(self.game_exe if self.game_ok else "", name, accept=is_sprite)
                if data:
                    img = Image.open(io.BytesIO(data)).convert("RGBA")
                    img.thumbnail((260, 340))
                    self.sprite_imgs[name] = ImageTk.PhotoImage(img)
                    found.append(name)
                    continue
            except Exception as e:
                log("WARN", "could not load sprite %s: %r" % (name, e))
            missing.append(name)
        if missing:
            self.status_msg = "No sprite found for %s. Drop their PNGs in the sprites folder, then restart." % (
                ", ".join(NAMES[n] for n in missing))
            log("WARN", "no sprites for: %s (looked in the sprites folder and the game files)" % ", ".join(missing))
        log("OK", "sprites ready: %s" % (", ".join(found) or "none"))

    def her_line(self):
        typed = self.chars[self.sprite_girl]["text"].get().strip()
        return "“%s”" % (typed or PREVIEW_LINES[self.sprite_girl])

    # -- animation --

    def tick(self):
        if self.state() == "withdrawn":
            self.after(200, self.tick)
            return
        self.t += 0.05
        cv = self.cv
        s = math.sin(self.t)
        for st in self.stars:
            st[2] -= st[3]
            if st[2] < -10:
                st[2] = H + 10
                st[1] = random.uniform(0, W)
            cv.coords(st[0], st[1], st[2])
        self.sweep_y = (self.sweep_y + 2) % (H + 60)
        cv.coords(self.sweep, 0, self.sweep_y - 60, W, self.sweep_y)
        for item, a, b, opt in self.pulses_static + self.pulses:
            cv.itemconfigure(item, **{opt: mix(a, b, (s + 1) / 2.0)})

        now = time.time()
        if now >= self.next_glitch and not self.overlay_active:
            self.glitch_frames = 4
            self.next_glitch = now + random.uniform(3.5, 7.0)
        if self.glitch_frames > 0:
            dx = random.choice([-4, -3, 3, 4])
            cv.coords(self.title_ghost1, 24 + dx, 10)
            cv.coords(self.title_ghost2, 24 - dx, 10)
            cv.itemconfigure(self.title_ghost1, state="normal")
            cv.itemconfigure(self.title_ghost2, state="normal")
            self.glitch_frames -= 1
        else:
            cv.itemconfigure(self.title_ghost1, state="hidden")
            cv.itemconfigure(self.title_ghost2, state="hidden")

        bob = math.sin(self.t * 1.6) * 6
        cv.coords(self.sprite_item, SPR_CX, 244 + bob)
        cv.itemconfigure(self.fb_ring, start=(self.t * 60) % 360)
        cv.itemconfigure(self.fb_ring2, start=(-self.t * 90) % 360)

        target = self.her_line()
        if target != self.bubble_target:
            self.bubble_target = target
            self.bubble_idx = 0
        if self.bubble_idx < len(target):
            self.bubble_idx += 1
            cv.itemconfigure(self.bubble_text_id, text=target[:self.bubble_idx])
        else:
            cursor = "_" if int(self.t * 4) % 2 == 0 else " "
            cv.itemconfigure(self.bubble_text_id, text=target + cursor)
        self.after(33, self.tick)

    def overlay(self, title, lines, seconds, done=None):
        """Full-window boot or launch screen. Calls done() when the timer runs out."""
        cv = self.cv
        self.overlay_active = True
        self.drag = None
        self.update_entries()
        cv.delete("overlay")
        cv.create_rectangle(0, 0, W, H, fill=PAL["bg"], outline="", tags="overlay")
        cv.create_text(W / 2.0, H / 2.0 - 110, text=title, font=("Segoe UI Black", 44),
                       fill=PAL["accent"], tags="overlay")
        sub = cv.create_text(W / 2.0, H / 2.0 - 20, text="", font=F_MONO, fill=PAL["ink"],
                             anchor="n", justify="center", tags="overlay")
        bx, by, bw = W / 2.0 - 220, H / 2.0 + 70, 440
        cv.create_rectangle(bx, by, bx + bw, by + 10, outline=PAL["edge"], fill=PAL["panel"], tags="overlay")
        bar = cv.create_rectangle(bx, by, bx, by + 10, fill=PAL["accent"], outline="", tags="overlay")
        start = time.time()

        def step():
            p = min(1.0, (time.time() - start) / max(0.01, seconds))
            cv.coords(bar, bx, by, bx + bw * p, by + 10)
            n = min(len(lines), int(p * len(lines)) + 1)
            cv.itemconfigure(sub, text="\n".join(lines[:n]))
            if p < 1.0:
                self.after(30, step)
                return
            cv.delete("overlay")
            self.overlay_active = False
            self.redraw()
            if done:
                done()

        step()

    def intro_done(self):
        self.say("Systems online. Let's link your girls.", "confirm")
        if not self.game_ok:
            self.auto_find_game()

    def animate_toggle(self, var):
        key = str(var)
        target = 1.0 if var.get() else 0.0
        start = 1.0 - target
        for i in range(1, 6):
            self.toggle_pos[key] = start + (target - start) * i / 5.0
            self.redraw()
            self.update_idletasks()
        self.toggle_pos.pop(key, None)

    def say(self, message, sound=None):
        """Status line under the pages."""
        self.status_msg = message
        if sound:
            play_sound(sound)
        self.redraw()

    def go(self, page):
        self.page = page
        play_sound("click")
        self.say(PAGE_HINTS[page])

    def open_logs(self):
        try:
            os.startfile(app_data_dir())
        except (OSError, AttributeError) as e:
            log("ERROR", "could not open the logs folder: %r" % (e,))
            self.say("Couldn't open the logs folder.", "error")

    # -- state and game files --

    def refresh_all(self):
        ok = bool(self.game_exe and valid_game_exe(self.game_exe))
        self.game_ok = ok
        self.game_info = game_version(self.game_exe) if ok else None
        self.mod = mod_state(self.game_exe) if ok else None
        self.cache_bytes = folder_bytes(self.cache_dir or self.default_cache()) if ok else 0
        src = self.game_exe if ok else ""
        if self.sprite_src != src:
            self.sprite_src = src
            self.reload_sprites()
        self.update_sprite_panel()
        self.redraw()

    def game_log_path(self):
        if self.game_ok:
            return os.path.join(os.path.dirname(self.game_exe), "game", "fishvoice_log.txt")
        return None

    def default_cache(self):
        return os.path.join(os.path.dirname(self.game_exe), "fish_voice_cache")

    def auto_find_game(self):
        where, found = find_game_anywhere()
        if found:
            self.set_game(found)
            self.say("Found DDLC through %s!" % where, "confirm")
            return True
        self.say("No copy found. Pick DDLC.exe for me.", "error")
        return False

    def find_game(self):
        if not self.auto_find_game():
            self.choose_exe()

    def set_game(self, path):
        self.game_exe = path
        if not self.cache_dir:
            self.cache_dir = self.default_cache()
        self.refresh_all()

    def choose_exe(self):
        path = filedialog.askopenfilename(title="Choose DDLC.exe", filetypes=[("DDLC", "DDLC.exe")])
        if not path:
            return
        if not valid_game_exe(path):
            play_sound("error")
            self.say("Wrong file. Pick DDLC.exe from the Doki Doki Literature Club folder.")
            return
        self.set_game(path)
        self.say("Game set.", "click")

    def choose_cache(self):
        path = filedialog.askdirectory(title="Choose the voice cache folder")
        if path:
            self.cache_dir = path
            self.say("Cache folder changed. Press save to keep it.", "click")
            self.redraw()

    def toggle_key(self):
        self.key_hidden = not self.key_hidden
        self.key_entry.configure(show="*" if self.key_hidden else "")
        self.redraw()

    def toggle_console(self):
        if self.console is not None and self.console.winfo_exists():
            self.console.close()
            self.say("Console closed.")
            return
        self.console = ConsoleWindow(self, self.game_log_path)
        log("OK", "console opened")

    def character_settings(self):
        out = {}
        for name in CHARACTERS:
            c = self.chars[name]
            out[name] = {
                "voice": c["voice"].get().strip(),
                "enabled": bool(c["enabled"].get()),
                "emotion": c["emotion"].get(),
                "volume": round(float(c["volume"].get()), 2),
            }
        return out

    def schedule_save(self, *_):
        if self._save_job is not None:
            self.after_cancel(self._save_job)
        self._save_job = self.after(400, self.autosave)

    def autosave(self):
        self._save_job = None
        self.save_all(quiet=True)

    def save_all(self, quiet=False):
        """Settings always go to AppData. The game-side config is rebuilt from them."""
        data = {
            "game_exe": self.game_exe,
            "cache_dir": self.cache_dir,
            "api_key": self.key_var.get().strip(),
            "model": self.model_var.get(),
            "hide_on_launch": bool(self.hide_on_launch.get()),
            "open_console": bool(self.open_console.get()),
            "characters": self.character_settings(),
            "master": round(float(self.master_var.get()), 2),
            "muted": bool(self.mute_var.get()),
            "sanitize": bool(self.sanitize_var.get()),
            "pronounce_text": self.pron_var.get().strip(),
        }
        SECRETS[:] = [data["api_key"]]
        save_settings(data)
        self.settings.update(data)
        if self.game_ok:
            self.write_game_config()
        log("OK", "settings saved to %s" % settings_path())
        if not quiet:
            self.say("Settings saved.", "confirm")

    def write_game_config(self):
        chars = self.character_settings()
        cfg = {
            "voices": {n: (chars[n]["voice"] if chars[n]["enabled"] else "") for n in CHARACTERS},
            "emotions": {n: chars[n]["emotion"] for n in CHARACTERS},
            "volumes": {n: chars[n]["volume"] for n in CHARACTERS},
            "cache_dir": self.cache_dir or self.default_cache(),
            "api_key": self.key_var.get().strip(),
            "model": self.model_var.get(),
            "muted": bool(self.mute_var.get()),
            "master": round(float(self.master_var.get()), 2),
            "sanitize": bool(self.sanitize_var.get()),
            "pronounce": parse_pronounce(self.pron_var.get()),
        }
        path = os.path.join(os.path.dirname(self.game_exe), "game", CONFIG_FILE)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)

    def check_updates_clicked(self):
        self.check_updates(manual=True)

    def check_updates(self, manual=False):
        if self.update_busy:
            return
        self.update_busy = True
        log("INFO", "checking for updates")
        def work():
            try:
                tag, url = fetch_latest_release()
                if tag and url and version_tuple(tag) > version_tuple(VERSION):
                    self.events.put(("update_found", (tag, url)))
                elif manual:
                    self.events.put(("status", "You have the latest version (%s)." % VERSION))
                else:
                    log("OK", "up to date (%s)" % VERSION)
            except Exception as e:
                log("WARN", "update check failed: %r" % (e,))
                if manual:
                    self.events.put(("error", "Could not check for updates. Are you online?"))
            finally:
                self.events.put(("update_done", None))
        threading.Thread(target=work, daemon=True).start()

    def apply_update(self):
        if not self.update_url or self.update_busy:
            return
        self.update_busy = True
        self.update_stage = "downloading"
        self.update_progress = 0.0
        self.redraw()
        url = self.update_url
        def work():
            try:
                path = download_update(url, progress=lambda p: self.events.put(("update_progress", p)))
                log("OK", "update downloaded: %s" % path)
                self.events.put(("update_ready", path))
            except Exception as e:
                log("ERROR", "update download failed: %r" % (e,))
                self.events.put(("error", "Update download failed. Try again."))
            finally:
                self.events.put(("update_done", None))
        threading.Thread(target=work, daemon=True).start()

    def clear_cache(self):
        if not self.game_ok:
            return
        folder = self.cache_dir or self.default_cache()
        n = clear_clips(folder)
        log("OK", "cache cleared: %d clips removed from %s" % (n, folder))
        self.refresh_all()
        self.say("Cache cleared. %d clips removed." % n, "confirm")

    def make_bug_report(self):
        import zipfile
        out = os.path.join(app_data_dir(), "bug-report-%s.zip" % time.strftime("%Y%m%d-%H%M%S"))
        secrets = [self.key_var.get().strip()]
        cache = (self.cache_dir or self.default_cache()) if self.game_ok else "none"
        info = [
            "DokiDub %s" % VERSION,
            "Python: %s" % sys.version.split()[0],
            "Platform: %s" % sys.platform,
            "game: %s" % (self.game_exe or "none"),
            "game version: %s" % (("%s, %d bytes" % self.game_info) if self.game_info else "unknown"),
            "mod: %s" % (self.mod or "unknown"),
            "model: %s" % self.model_var.get(),
            "cache: %s (%s)" % (cache, human_size(self.cache_bytes)),
            "muted: %s  volume: %s  sanitize: %s" % (bool(self.mute_var.get()), self.master_var.get(),
                                                       bool(self.sanitize_var.get())),
            "api key set: %s" % bool(secrets[0]),
        ]
        try:
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("info.txt", "\n".join(info) + "\n")
                for label, path in (("launcher.log", launcher_log_path()), ("game_log.txt", self.game_log_path())):
                    if path and os.path.isfile(path):
                        with open(path, "r", encoding="utf-8", errors="replace") as f:
                            z.writestr(label, redact(f.read(), secrets))
                if self.game_ok:
                    cfg = os.path.join(os.path.dirname(self.game_exe), "game", CONFIG_FILE)
                    if os.path.isfile(cfg):
                        with open(cfg, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        data.pop("api_key", None)
                        z.writestr("game_config.json", json.dumps(data, indent=2))
            log("OK", "bug report saved: %s" % out)
            self.say("Bug report saved. Send that zip with your issue.", "confirm")
            try:
                os.startfile(app_data_dir())
            except (OSError, AttributeError):
                pass
        except Exception as e:
            log("ERROR", "bug report failed: %r" % (e,))
            self.say("Could not make the bug report. Check the console.", "error")

    def install(self):
        if not self.game_ok:
            play_sound("error")
            self.say("Choose DDLC.exe first.")
            return
        self.save_all()
        src = bundled("mod", MOD_FILE)
        if not os.path.isfile(src):
            play_sound("error")
            self.say("The mod file is missing from this build.")
            return
        state = mod_state(self.game_exe)
        dest = os.path.join(os.path.dirname(self.game_exe), "game", MOD_FILE)
        shutil.copy2(src, dest)
        os.makedirs(self.cache_dir or self.default_cache(), exist_ok=True)
        log("OK", "mod %s: %s" % (state, dest))
        message = {
            "install": "Installed. Go meet them.",
            "update": "Updated to the newest mod.",
            "current": "Already up to date. Reinstalled to be safe.",
        }[state]
        self.refresh_all()
        self.say(message, "confirm")

    def remove(self):
        if not self.game_ok:
            return
        if not messagebox.askyesno("Remove mod", "Remove the DokiDub mod from the game? "
                                   "Your settings and voice cache are kept."):
            return
        for name in (MOD_FILE, CONFIG_FILE):
            path = os.path.join(os.path.dirname(self.game_exe), "game", name)
            if os.path.isfile(path):
                os.remove(path)
        self.refresh_all()
        self.say("Mod removed. Settings and cache are safe.", "click")

    def launch(self):
        log("INFO", "launch requested")
        if not self.game_ok:
            play_sound("error")
            self.say("Choose DDLC.exe first.")
            return
        self.save_all()
        play_sound("launch")
        self.overlay("LINKING", LAUNCH_LINES, 1.4, done=self.start_game)

    def start_game(self):
        try:
            proc = subprocess.Popen([self.game_exe], cwd=os.path.dirname(self.game_exe))
        except OSError as e:
            log("ERROR", "could not start the game: %r" % (e,))
            play_sound("error")
            messagebox.showerror("Could not start", str(e))
            return
        log("OK", "game started (process %s)" % proc.pid)
        self.say("Have fun!")
        if self.hide_on_launch.get():
            log("INFO", "hide-to-tray is on, hiding the launcher")
            threading.Thread(target=self.watch_game, args=(proc,), daemon=True).start()
            self.hide_to_tray()

    def watch_game(self, proc):
        # DDLC.exe can hand off to a child process and exit at once, so proc.wait() is not reliable.
        # Watch for the game by its process name until it has really gone.
        started = time.time()
        seen = False
        gone_for = 0
        while True:
            time.sleep(2)
            running = game_running()
            if running is None:
                if time.time() - started > 60:
                    break
                continue
            if running:
                seen = True
                gone_for = 0
            elif seen:
                gone_for += 1
                if gone_for >= 2:
                    break
            elif time.time() - started > 60:
                log("WARN", "game process was not seen, bringing the launcher back")
                break
        log("INFO", "game closed, bringing the launcher back")
        self.events.put(("show", None))

    def preview(self, name):
        voice = self.chars[name]["voice"].get().strip()
        key = self.key_var.get().strip()
        self.sprite_girl = name
        self.update_sprite_panel()
        if not voice or not key:
            play_sound("error")
            self.say("Add a voice ID and your API key first.")
            log("WARN", "preview %s: missing voice ID or API key" % name)
            self.redraw()
            return
        model = self.model_var.get()
        emotion = self.chars[name]["emotion"].get()
        spoken = self.chars[name]["text"].get().strip() or PREVIEW_LINES[name]
        text = "[%s] %s" % (emotion, spoken)
        gain = float(self.chars[name]["volume"].get())
        self.say("Listening to %s..." % NAMES[name], "click")
        self.redraw()

        def work():
            try:
                log("INFO", "preview %s: asking Fish (%s, volume %d%%)" % (name, model, round(gain * 100)))
                data = scale_wav(fish_speak(key, model, voice, text), gain)
                path = os.path.join(tempfile.gettempdir(), "dokidub_preview_%s.wav" % name)
                with open(path, "wb") as f:
                    f.write(data)
                log("OK", "preview %s: got %d bytes, playing" % (name, len(data)))
                self.events.put(("play", path))
                self.events.put(("status", "Playing %s." % NAMES[name]))
            except urllib.error.HTTPError as e:
                log("ERROR", "preview %s: Fish returned HTTP %s" % (name, e.code))
                self.events.put(("error", "Fish said no (HTTP %s). Check the key and voice ID." % e.code))
            except Exception as e:
                log("ERROR", "preview %s failed: %r" % (name, e))
                self.events.put(("error", "Preview failed. Check the console for details."))

        threading.Thread(target=work, daemon=True).start()

    # -- tray --

    def hide_to_tray(self):
        if pystray is None:
            log("WARN", "pystray is missing, minimizing to the taskbar instead")
            self.iconify()
            return
        self.withdraw()
        if self.tray_icon is None:
            try:
                self.tray_icon = self.make_tray()
                if hasattr(self.tray_icon, "run_detached"):
                    self.tray_icon.run_detached()
                else:
                    threading.Thread(target=self.tray_icon.run, daemon=True).start()
                log("OK", "hidden in the system tray")
            except Exception as e:
                log("ERROR", "tray icon failed: %r" % (e,))
                self.tray_icon = None
                self.deiconify()
                return
        play_sound("tray")

    def make_tray(self):
        if Image is not None and os.path.isfile(bundled("DokiDub.ico")):
            img = Image.open(bundled("DokiDub.ico")).convert("RGBA").resize((64, 64))
        elif Image is not None:
            img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            ImageDraw.Draw(img).ellipse((4, 4, 60, 60), fill=PAL["accent"])
        else:
            raise RuntimeError("Pillow is missing")
        menu = pystray.Menu(
            pystray.MenuItem("Open DokiDub", lambda i, it: self.events.put(("show", None)), default=True),
            pystray.MenuItem("Launch Game", lambda i, it: self.events.put(("launch", None))),
            pystray.MenuItem("Mute voices", lambda i, it: self.events.put(("mute", None)),
                             checked=lambda item: bool(self.settings.get("muted", False))),
            pystray.MenuItem("Quit", lambda i, it: self.events.put(("quit", None))),
        )
        return pystray.Icon("DokiDub", img, "DokiDub", menu)

    def poll_events(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "show":
                    self.show_window()
                    play_sound("confirm")
                    self.say("Welcome back.")
                elif kind == "launch":
                    self.show_window()
                    self.launch()
                elif kind == "update_found":
                    self.update_tag, self.update_url = value
                    log("OK", "update available: %s" % self.update_tag)
                    play_sound("confirm")
                    self.say("New launcher %s is available. See the box on the station page." % self.update_tag)
                    self.redraw()
                elif kind == "update_done":
                    self.update_busy = False
                    self.redraw()
                elif kind == "update_progress":
                    self.update_progress = value
                    self.redraw()
                elif kind == "update_ready":
                    # The setup runs on its own: it closes this launcher, installs, reopens DokiDub
                    # and deletes itself.
                    try:
                        subprocess.Popen([value, "--auto-update"])
                    except OSError as e:
                        log("ERROR", "could not start the update: %r" % (e,))
                        self.update_stage = None
                        self.say("Could not start the update.", "error")
                        self.redraw()
                        continue
                    self.update_stage = "installing"
                    self.redraw()
                    self.after(2500, self.quit_app)
                elif kind == "mute":
                    self.mute_var.set(not bool(self.mute_var.get()))
                    play_sound("click")
                    self.say("Voices muted." if self.mute_var.get() else "Voices back on.")
                elif kind == "quit":
                    self.quit_app()
                    return
                elif kind == "error":
                    play_sound("error")
                    self.say(value)
                elif kind == "status":
                    self.say(value)
                elif kind == "play":
                    try:
                        winsound.PlaySound(value, winsound.SND_FILENAME | winsound.SND_ASYNC)
                    except Exception as e:
                        log("ERROR", "could not play preview: %r" % (e,))
        except queue.Empty:
            pass
        self.after(100, self.poll_events)

    def show_window(self):
        self.deiconify()
        self.lift()
        self.attributes("-alpha", 1.0)
        if self.tray_icon is not None:
            self.tray_icon.stop()
            self.tray_icon = None

    def quit_app(self):
        if self.tray_icon is not None:
            self.tray_icon.stop()
        self.destroy()


if __name__ == "__main__":
    SFX_DIR = ensure_sounds()
    DokiDub().mainloop()
