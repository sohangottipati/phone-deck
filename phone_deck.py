#!/usr/bin/env python3
"""
Phone Deck: turn an old Android phone into a Stream Deck for your PC.

Most people should double-click "Phone Deck.pyw" (or PhoneDeck.exe) instead:
that opens a small window with the phone link and no terminal. This file is
the server itself, and it still runs on its own from a terminal:

    python phone_deck.py            --port 8770   --test   --new-key

CUSTOMIZE
  The first run creates deck.json. Edit it with the editor (Edit buttons in the window,
  or http://127.0.0.1:8770/edit?k=KEY on this PC) or by hand: the phones update live.
  Each button has a label, a color, an optional icon and an action:

    {"type": "hotkey", "keys": "ctrl+shift+m"}           press a key combo
    {"type": "media",  "key": "play_pause"}              play_pause, next, prev, vol_up, vol_down, mute
    {"type": "open",   "target": "https://youtube.com"}  website, file, folder or app URI (spotify:)
    {"type": "run",    "cmd": "calc"}                    run a command
    {"type": "text",   "text": "gg wp"}                  type text
    {"type": "multi",  "steps": [ ...actions... ], "delay": 0.1}

  Icons (optional "icon" field; otherwise one is picked from the action/label):
    mic-off headphones crop prev play-pause next vol-down vol-up mute music chat
    youtube calculator activity monitor sparkle folder lock message copy paste
    globe terminal keyboard bolt

  Key names for hotkeys: ctrl shift alt win, a-z, 0-9, f1-f24, esc tab enter space
  backspace delete home end page_up page_down up down left right print_screen
"""
import argparse
import asyncio
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser

# ---------------------------------------------------------------- paths
if getattr(sys, "frozen", False):
    # PyInstaller exe: files ship inside the bundle, settings live in %APPDATA%
    BUNDLE = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    DATA = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "PhoneDeck")
else:
    BUNDLE = DATA = os.path.dirname(os.path.abspath(__file__))
os.makedirs(DATA, exist_ok=True)
CONFIG = os.path.join(DATA, "deck.json")
KEYFILE = os.path.join(DATA, "deck_key.txt")
PAGE_FILE = os.path.join(BUNDLE, "deck_page.html")
EDIT_FILE = os.path.join(BUNDLE, "edit_page.html")
DEFAULT_PORT = 8770
# Release builds set this from the release tag (see .github/workflows/build.yml).
VERSION = "1.1.0"

DEFAULT_DECK = {
    "pages": [
        {
            "name": "Main",
            "buttons": [
                {"label": "Mute Mic", "color": "#c0392b", "action": {"type": "hotkey", "keys": "ctrl+shift+m"}},
                {"label": "Deafen", "color": "#8e44ad", "action": {"type": "hotkey", "keys": "ctrl+shift+d"}},
                {"label": "Screenshot", "color": "#2980b9", "action": {"type": "hotkey", "keys": "win+shift+s"}},
                {"label": "Prev", "color": "#27ae60", "action": {"type": "media", "key": "prev"}},
                {"label": "Play / Pause", "color": "#27ae60", "action": {"type": "media", "key": "play_pause"}},
                {"label": "Next", "color": "#27ae60", "action": {"type": "media", "key": "next"}},
                {"label": "Vol -", "color": "#16a085", "action": {"type": "media", "key": "vol_down"}},
                {"label": "Mute", "color": "#16a085", "action": {"type": "media", "key": "mute"}},
                {"label": "Vol +", "color": "#16a085", "action": {"type": "media", "key": "vol_up"}},
            ],
        },
        {
            "name": "Apps",
            "buttons": [
                {"label": "Spotify", "color": "#1db954", "action": {"type": "open", "target": "spotify:"}},
                {"label": "Discord", "color": "#5865f2", "action": {"type": "open", "target": "discord:"}},
                {"label": "YouTube", "color": "#e62117", "action": {"type": "open", "target": "https://youtube.com"}},
                {"label": "Calculator", "color": "#4b5563", "action": {"type": "run", "cmd": "calc"}},
                {"label": "Task Manager", "color": "#4b5563", "action": {"type": "hotkey", "keys": "ctrl+shift+esc"}},
                {"label": "Show Desktop", "color": "#4b5563", "action": {"type": "hotkey", "keys": "win+d"}},
                {"label": "Claude", "color": "#d97757", "action": {"type": "open", "target": "https://claude.ai"}},
                {"label": "Downloads", "color": "#4b5563", "action": {"type": "open", "target": "~/Downloads"}},
                {"label": "Lock PC", "color": "#7f1d1d",
                 "action": {"type": "run", "cmd": "rundll32.exe user32.dll,LockWorkStation"}},
            ],
        },
        {
            "name": "Chat",
            "buttons": [
                {"label": "gg", "color": "#34495e", "action": {"type": "text", "text": "gg"}},
                {"label": "brb", "color": "#34495e", "action": {"type": "text", "text": "brb"}},
                {"label": "Copy", "color": "#2c3e50", "action": {"type": "hotkey", "keys": "ctrl+c"}},
                {"label": "Paste", "color": "#2c3e50", "action": {"type": "hotkey", "keys": "ctrl+v"}},
            ],
        },
    ]
}

ICONS = {
    "mic-off", "headphones", "crop", "prev", "play-pause", "next", "vol-down", "vol-up", "mute",
    "music", "chat", "youtube", "calculator", "activity", "monitor", "sparkle", "folder", "lock",
    "message", "copy", "paste", "globe", "terminal", "keyboard", "bolt",
}
MEDIA_ICONS = {"play_pause": "play-pause", "next": "next", "prev": "prev",
               "vol_up": "vol-up", "vol_down": "vol-down", "mute": "mute"}
LABEL_ICONS = [  # first keyword found in the label (or open target) wins
    ("mic", "mic-off"), ("deafen", "headphones"), ("headphone", "headphones"),
    ("screenshot", "crop"), ("snip", "crop"), ("spotify", "music"), ("music", "music"),
    ("discord", "chat"), ("youtube", "youtube"), ("video", "youtube"), ("calc", "calculator"),
    ("task", "activity"), ("desktop", "monitor"), ("claude", "sparkle"), ("download", "folder"),
    ("folder", "folder"), ("lock", "lock"), ("copy", "copy"), ("paste", "paste"),
]
TYPE_ICONS = {"text": "message", "run": "terminal", "hotkey": "keyboard", "multi": "bolt"}


# ---------------------------------------------------------------- helpers
def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def get_key(new=False):
    if not new and os.path.exists(KEYFILE):
        with open(KEYFILE) as f:
            k = f.read().strip()
        if k:
            return k
    # easy to type on a phone: lowercase letters and digits without look-alikes (~50 bits)
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    k = "".join(secrets.choice(alphabet) for _ in range(10))
    with open(KEYFILE, "w") as f:
        f.write(k)
    return k


def load_deck():
    if not os.path.exists(CONFIG):
        with open(CONFIG, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_DECK, f, indent=2)
    try:
        with open(CONFIG, encoding="utf-8") as f:
            deck = json.load(f)
        if not isinstance(deck, dict) or not isinstance(deck.get("pages"), list):
            raise ValueError('needs a "pages" list')
        return deck, None
    except (ValueError, OSError) as e:
        return None, f"deck.json has a mistake: {e}"


def pick_icon(b):
    icon = str(b.get("icon", "")).strip().lower()
    if icon in ICONS:
        return icon
    action = b.get("action") if isinstance(b.get("action"), dict) else {}
    t = action.get("type")
    if t == "media" and action.get("key") in MEDIA_ICONS:
        return MEDIA_ICONS[action["key"]]
    hay = (str(b.get("label", "")) + " " + str(action.get("target", "")) + " " + str(action.get("cmd", ""))).lower()
    for word, name in LABEL_ICONS:
        if word in hay:
            return name
    if t == "open":
        target = str(action.get("target", ""))
        return "globe" if target.startswith(("http://", "https://")) else "folder"
    return TYPE_ICONS.get(t, "bolt")


def public_deck(deck):
    """What the phone gets: labels, colors and icon names. Never the actions."""
    pages = []
    for p in deck["pages"]:
        if not isinstance(p, dict):
            continue
        btns = []
        for b in p.get("buttons", []):
            if isinstance(b, dict):
                btns.append({"label": str(b.get("label", "?")), "color": str(b.get("color", "#444")),
                             "icon": pick_icon(b)})
        pages.append({"name": str(p.get("name", "Page")), "buttons": btns})
    return {"pages": pages}


def read_page(path=PAGE_FILE):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        name = os.path.basename(path)
        return f"<h1>{name} is missing</h1><p>Keep it in the same folder as phone_deck.py.</p>"


MAX_TABS, MAX_BUTTONS = 30, 60


def clean_deck(d):
    """Check a deck sent by the editor and tidy it. Unknown fields are kept. Raises ValueError."""
    if not isinstance(d, dict) or not isinstance(d.get("pages"), list):
        raise ValueError('needs a "pages" list')
    if not d["pages"]:
        raise ValueError("a deck needs at least one tab")
    if len(d["pages"]) > MAX_TABS:
        raise ValueError(f"at most {MAX_TABS} tabs")
    pages = []
    for p in d["pages"]:
        if not isinstance(p, dict) or not isinstance(p.get("buttons", []), list):
            raise ValueError("every tab needs a name and a list of buttons")
        if len(p.get("buttons", [])) > MAX_BUTTONS:
            raise ValueError(f"at most {MAX_BUTTONS} buttons on a tab")
        buttons = []
        for b in p.get("buttons", []):
            if not isinstance(b, dict) or not isinstance(b.get("action"), dict):
                raise ValueError("every button needs an action")
            b = dict(b)
            b["label"] = str(b.get("label", "")).strip()[:60] or "?"
            b["color"] = str(b.get("color", "#444444")).strip()[:20] or "#444444"
            if not str(b.get("icon", "")).strip():
                b.pop("icon", None)
            buttons.append(b)
        page = dict(p)
        page["name"] = str(p.get("name", "")).strip()[:30] or "Tab"
        page["buttons"] = buttons
        pages.append(page)
    out = dict(d)
    out["pages"] = pages
    return out


def save_deck(deck):
    """Write deck.json in one step, so the server never reads half a file."""
    tmp = CONFIG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(deck, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, CONFIG)
    return os.path.getmtime(CONFIG)


def editor_rules():
    """What the editor needs to pick icons exactly like public_deck() does."""
    return {"icons": sorted(ICONS), "media": MEDIA_ICONS, "labelIcons": LABEL_ICONS, "typeIcons": TYPE_ICONS}


# ---------------------------------------------------------------- actions
class Actions:
    def __init__(self, test=False):
        self.test = test
        self.kb = None
        if test:
            return
        from pynput.keyboard import Controller, Key as K
        self.kb = Controller()
        self.special = {
            "ctrl": K.ctrl, "control": K.ctrl, "shift": K.shift, "alt": K.alt,
            "win": K.cmd, "cmd": K.cmd, "super": K.cmd,
            "esc": K.esc, "escape": K.esc, "tab": K.tab, "enter": K.enter, "return": K.enter,
            "space": K.space, "backspace": K.backspace, "delete": K.delete, "del": K.delete,
            "home": K.home, "end": K.end, "page_up": K.page_up, "page_down": K.page_down,
            "up": K.up, "down": K.down, "left": K.left, "right": K.right, "caps_lock": K.caps_lock,
        }
        for i in range(1, 25):
            if hasattr(K, f"f{i}"):
                self.special[f"f{i}"] = getattr(K, f"f{i}")
        if hasattr(K, "print_screen"):
            self.special["print_screen"] = K.print_screen
        self.media = {
            "play_pause": K.media_play_pause, "next": K.media_next, "prev": K.media_previous,
            "vol_up": K.media_volume_up, "vol_down": K.media_volume_down, "mute": K.media_volume_mute,
        }

    def _key(self, name):
        name = name.strip().lower()
        if name in self.special:
            return self.special[name]
        if len(name) == 1:
            return name
        raise ValueError(f"unknown key '{name}'")

    def do(self, action):
        t = action.get("type")
        if self.test:
            if t != "multi":
                return
        if t == "hotkey":
            keys = [self._key(k) for k in str(action.get("keys", "")).split("+") if k.strip()]
            for k in keys:
                self.kb.press(k)
            time.sleep(0.03)
            for k in reversed(keys):
                self.kb.release(k)
        elif t == "media":
            k = self.media.get(action.get("key"))
            if k is None:
                raise ValueError(f"unknown media key '{action.get('key')}'")
            self.kb.press(k)
            self.kb.release(k)
        elif t == "text":
            self.kb.type(str(action.get("text", "")))
        elif t == "open":
            target = os.path.expanduser(str(action.get("target", "")))
            if hasattr(os, "startfile"):
                os.startfile(target)
            elif target.startswith(("http://", "https://")):
                webbrowser.open(target)
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", target])
        elif t == "run":
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen(str(action.get("cmd", "")), shell=True, creationflags=flags)
        elif t == "multi":
            delay = float(action.get("delay", 0.1))
            for step in action.get("steps", []):
                if isinstance(step, dict):
                    self.do(step)
                    time.sleep(delay)
        else:
            raise ValueError(f"unknown action type '{t}'")


# ---------------------------------------------------------------- PC stats
LHM_URL = "http://127.0.0.1:8085/data.json"  # LibreHardwareMonitor's "Remote Web Server"


def _num(v):
    """'48,5 °C' / '120.50' / '[N/A]' -> float or None."""
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(v or ""))
    return float(m.group(0).replace(",", ".")) if m else None


def parse_lhm(tree):
    """Pick CPU and GPU temperatures (and GPU load) out of LibreHardwareMonitor's data.json."""
    out = {"cpu": [], "gpu": [], "gpu_load": []}

    def kind_of(sensor_id, hw):
        sid = sensor_id.lower()
        if sid.startswith(("/intelcpu", "/amdcpu", "/cpu")):
            return "cpu"
        if sid.startswith(("/gpu", "/nvidiagpu", "/atigpu")):
            return "gpu"
        h = hw.lower()  # older versions have no SensorId: guess from the hardware's icon/name
        if "cpu" in h or "ryzen" in h or "intel core" in h:
            return "cpu"
        if any(w in h for w in ("nvidia", "geforce", "radeon", "gpu", "ati.png", "arc")):
            return "gpu"
        return None

    def walk(node, hw, group):
        if not isinstance(node, dict):
            return
        text = str(node.get("Text", ""))
        img = str(node.get("ImageURL", ""))
        children = node.get("Children") or []
        if children:
            if any(x in img for x in ("cpu.png", "nvidia.png", "ati.png", "amd.png", "intel.png", "gpu")) or not hw:
                hw_next = text + " " + img if any(x in img for x in ("cpu", "nvidia", "ati", "amd", "intel", "gpu")) else hw
            else:
                hw_next = hw
            for c in children:
                walk(c, hw_next, text)
            return
        value = str(node.get("Value", ""))
        sid = str(node.get("SensorId", ""))
        stype = str(node.get("Type", "")) or ("Temperature" if "\u00b0C" in value else "Load" if group == "Load" else "")
        kind = kind_of(sid, hw)
        v = _num(value)
        if kind is None or v is None:
            return
        if stype == "Temperature" or "/temperature/" in sid:
            out[kind].append((text, v))
        elif kind == "gpu" and (stype == "Load" or "/load/" in sid) and "core" in text.lower():
            out["gpu_load"].append(v)

    walk(tree, "", "")

    def best(items, prefer):
        for word in prefer:
            for name, v in items:
                if word in name.lower() and v > 0:
                    return v, name
        vals = [(v, n) for n, v in items if v > 0]
        return max(vals) if vals else (None, None)

    cpu_t, cpu_n = best(out["cpu"], ("package", "tctl", "tdie", "core max", "core average"))
    gpu_t, _ = best(out["gpu"], ("gpu core", "core", "edge"))
    return {"cpu_temp": cpu_t, "cpu_src": cpu_n, "gpu_temp": gpu_t,
            "gpu_load": out["gpu_load"][0] if out["gpu_load"] else None}


class PcStats:
    """CPU, RAM, disk and network from psutil; NVIDIA GPUs from nvidia-smi;
    temperatures from psutil (Linux) or LibreHardwareMonitor (Windows)."""

    def __init__(self):
        import psutil
        self.ps = psutil
        psutil.cpu_percent(None)
        self.net_last = (time.time(), psutil.net_io_counters())
        self.smi = shutil.which("nvidia-smi")
        self.disk = (os.environ.get("SystemDrive", "C:") + "\\") if os.name == "nt" else "/"
        self.lhm = None          # last LibreHardwareMonitor reading
        self.lhm_retry = 0.0     # when to try LHM again after a failure
        self.cores = psutil.cpu_count(logical=True) or 0

    def collect(self):
        """Blocking: run in an executor."""
        ps = self.ps
        cpu = {"pct": round(ps.cpu_percent(None)), "cores": self.cores, "temp": None, "temp_src": None}
        try:
            f = ps.cpu_freq()
            if f and f.current:
                cpu["freq"] = round(f.current / 1000, 1)
        except Exception:
            pass
        if hasattr(ps, "sensors_temperatures"):
            try:
                temps = ps.sensors_temperatures() or {}
                for chip in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz"):
                    for t in temps.get(chip, []):
                        if t.current:
                            cpu["temp"], cpu["temp_src"] = t.current, t.label or chip
                            break
                    if cpu["temp"] is not None:
                        break
            except Exception:
                pass

        vm = ps.virtual_memory()
        ram = {"used": round((vm.total - vm.available) / 2**30, 1), "total": round(vm.total / 2**30, 1),
               "pct": round(vm.percent)}

        disk = None
        try:
            du = ps.disk_usage(self.disk)
            disk = {"label": self.disk.rstrip("\\") or "/", "used": round(du.used / 2**30),
                    "total": round(du.total / 2**30), "pct": round(du.percent)}
        except OSError:
            pass

        now, io = time.time(), ps.net_io_counters()
        t0, io0 = self.net_last
        dt = max(0.001, now - t0)
        net = {"down": max(0, (io.bytes_recv - io0.bytes_recv) / dt), "up": max(0, (io.bytes_sent - io0.bytes_sent) / dt)}
        self.net_last = (now, io)

        gpu = self._nvidia()
        return {"cpu": cpu, "ram": ram, "disk": disk, "net": net, "gpu": gpu,
                "uptime": round(time.time() - ps.boot_time())}

    def _nvidia(self):
        if not self.smi:
            return None
        try:
            r = subprocess.run(
                [self.smi, "--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw,fan.speed",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=2, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            line = r.stdout.strip().splitlines()[0]
        except Exception:
            return None
        f = [x.strip() for x in line.split(",")]
        if len(f) < 7:
            return None
        used, total = _num(f[3]), _num(f[4])
        return {"name": f[0].replace("NVIDIA ", "").replace("GeForce ", ""), "temp": _num(f[1]), "pct": _num(f[2]),
                "mem_used": round(used / 1024, 1) if used is not None else None,
                "mem_total": round(total / 1024, 1) if total else None,
                "power": _num(f[5]), "fan": _num(f[6])}

    async def read_lhm(self, session):
        """Non-blocking: LibreHardwareMonitor's web server, if it's running. Retries every 30 s."""
        if time.time() < self.lhm_retry:
            return self.lhm
        try:
            async with session.get(LHM_URL, timeout=0.8) as r:
                self.lhm = parse_lhm(await r.json(content_type=None))
        except Exception:
            self.lhm = None
            self.lhm_retry = time.time() + 30
        return self.lhm

    def merge(self, stats, lhm):
        if lhm:
            if stats["cpu"]["temp"] is None and lhm.get("cpu_temp") is not None:
                stats["cpu"]["temp"], stats["cpu"]["temp_src"] = lhm["cpu_temp"], lhm["cpu_src"]
            if lhm.get("gpu_temp") is not None:
                if stats["gpu"] is None:
                    stats["gpu"] = {"name": "GPU", "temp": lhm["gpu_temp"], "pct": lhm.get("gpu_load")}
                elif stats["gpu"].get("temp") is None:
                    stats["gpu"]["temp"] = lhm["gpu_temp"]
        if stats["cpu"]["temp"] is None and os.name == "nt":
            stats["hint"] = "CPU temp: run LibreHardwareMonitor with its web server on"
        return stats


# ---------------------------------------------------------------- server
class DeckServer:
    """The aiohttp server, run on its own thread so a window (or a terminal) can drive it.

    on_event(kind, data) is called from the server thread with:
      ("log", str)  ("clients", int)  ("press", {"label", "ok", "error"})  ("stopped", error_or_None)
    """

    def __init__(self, port=DEFAULT_PORT, test=False, on_event=None):
        self.port = port
        self.test = test
        self.key = get_key()
        self.on_event = on_event or (lambda kind, data: None)
        self.actions = Actions(test)
        self.loop = None
        self.thread = None
        self.clients = set()
        self.watching = set()   # phones showing the Stats tab
        self.stats = None
        self.stats_due = 0.0
        self.deck, self.err, self.mtime = None, None, None
        self._halt = threading.Event()

    # -- public
    @property
    def url(self):
        return f"http://{lan_ip()}:{self.port}/?k={self.key}"

    @property
    def editor_url(self):
        return f"http://127.0.0.1:{self.port}/edit?k={self.key}"

    def _editor_ok(self, request, header_only=False):
        """The editor can change what buttons run, so only this PC may use it: the request must come
        from this PC, name it as the host (stops DNS rebinding), and carry the key (in a header for
        changes, which other websites can't send without asking first)."""
        host = (request.host or "").rsplit(":", 1)[0].strip("[]").lower() if request.host else ""
        key = request.headers.get("X-Deck-Key") or ("" if header_only else request.query.get("k"))
        return (request.remote in ("127.0.0.1", "::1") and host in ("127.0.0.1", "localhost", "::1")
                and key == self.key)

    def start(self):
        self.thread = threading.Thread(target=self._run, name="phone-deck", daemon=True)
        self.thread.start()

    def stop(self):
        self._halt.set()
        if self.thread:
            self.thread.join(timeout=5)

    def notify(self, kind="info", title="Phone Deck", text=""):
        """Buzz every connected phone and show a banner. Safe to call from any thread."""
        if self.loop and self.loop.is_running():
            asyncio.run_coroutine_threadsafe(self._broadcast_notify(kind, title, text), self.loop)

    async def _broadcast_notify(self, kind, title, text):
        msg = json.dumps({"notify": {"kind": kind, "title": title[:80], "text": text[:160]}})
        for ws in list(self.clients):
            try:
                await ws.send_str(msg)
            except Exception:
                pass
        self._emit("log", f"Buzzed {len(self.clients)} phone(s): {title}" + (f" ({text})" if text else ""))
        return len(self.clients)

    def new_key(self):
        self.key = get_key(new=True)
        # disconnect phones that used the old key
        if self.loop:
            for ws in list(self.clients):
                asyncio.run_coroutine_threadsafe(ws.close(), self.loop)
        return self.key

    # -- internals
    def _emit(self, kind, data=None):
        try:
            self.on_event(kind, data)
        except Exception:
            pass

    def _reload(self):
        try:
            m = os.path.getmtime(CONFIG)
        except OSError:
            m = None
        if m is not None and m == self.mtime:
            return False
        deck, err = load_deck()  # also recreates a deleted deck.json
        try:
            self.mtime = os.path.getmtime(CONFIG)
        except OSError:
            self.mtime = None
        if deck is not None:
            self.deck, self.err = deck, None
            self._emit("log", "Loaded deck.json")
        else:
            self.err = err
            self._emit("log", err)
        return True

    async def _send_stats(self, session):
        if self.stats is None:
            msg = {"stats": {"error": "Install psutil on the PC to see stats"}}
        else:
            try:
                data = await asyncio.get_running_loop().run_in_executor(None, self.stats.collect)
                data = self.stats.merge(data, await self.stats.read_lhm(session))
                msg = {"stats": data}
            except Exception as e:
                msg = {"stats": {"error": f"Couldn't read stats: {e}"}}
        text = json.dumps(msg)
        for ws in list(self.watching):
            try:
                await ws.send_str(text)
            except Exception:
                self.watching.discard(ws)

    def _payload(self):
        msg = {"deck": public_deck(self.deck) if self.deck else {"pages": []}}
        if self.err:
            msg["error"] = self.err
        return json.dumps(msg)

    def _run(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._main())
            self._emit("stopped", None)
        except OSError as e:
            busy = getattr(e, "errno", None) in (98, 10048) or "address already in use" in str(e).lower()
            self._emit("stopped", f"Port {self.port} is already in use. Is Phone Deck already open?" if busy else str(e))
        except Exception as e:
            self._emit("stopped", str(e))
        finally:
            self.loop.close()

    async def _main(self):
        from aiohttp import web, WSMsgType

        async def index(request):
            if request.query.get("k") != self.key:
                return web.Response(status=403, text="Wrong or missing key. Use the full link from the Phone Deck window.")
            return web.Response(text=read_page(), content_type="text/html",
                                headers={"Cache-Control": "no-store"})

        async def ws_handler(request):
            if request.query.get("k") != self.key:
                return web.Response(status=403)
            ws = web.WebSocketResponse(heartbeat=10)
            await ws.prepare(request)
            self.clients.add(ws)
            self._emit("clients", len(self.clients))
            self._emit("log", f"Phone connected ({request.remote})")
            await ws.send_str(self._payload())
            try:
                async for msg in ws:
                    if msg.type != WSMsgType.TEXT:
                        continue
                    try:
                        data = json.loads(msg.data)
                    except ValueError:
                        continue
                    if isinstance(data, dict) and "view" in data:
                        if data["view"] == "stats":
                            self.watching.add(ws)
                            self.stats_due = 0  # send right away
                        else:
                            self.watching.discard(ws)
                        continue
                    try:
                        pi, bi = int(data["press"][0]), int(data["press"][1])
                        if pi < 0 or bi < 0:
                            raise IndexError
                        btn = self.deck["pages"][pi]["buttons"][bi]
                        action = btn["action"]
                        if not isinstance(action, dict):
                            raise TypeError
                    except (ValueError, KeyError, IndexError, TypeError):
                        continue
                    label = str(btn.get("label", "?"))
                    try:
                        await asyncio.get_running_loop().run_in_executor(None, self.actions.do, action)
                        await ws.send_str(json.dumps({"ok": [pi, bi]}))
                        self._emit("press", {"label": label, "ok": True, "action": action})
                    except Exception as e:  # show the problem on the phone too
                        await ws.send_str(json.dumps({"fail": [pi, bi], "error": str(e)}))
                        self._emit("press", {"label": label, "ok": False, "error": str(e)})
            finally:
                self.clients.discard(ws)
                self.watching.discard(ws)
                self._emit("clients", len(self.clients))
                self._emit("log", "Phone disconnected")
            return ws

        async def notify(request):
            # From this PC no key is needed (that's where Claude Code's hook runs);
            # from anywhere else the key is required, like every other route.
            local = request.remote in ("127.0.0.1", "::1")
            if not local and request.query.get("k") != self.key:
                return web.Response(status=403)
            kind, title, text = parse_notify(await request.text(), request.query)
            n = await self._broadcast_notify(kind, title, text)
            return web.json_response({"phones": n})

        async def broadcast_deck():
            for ws in list(self.clients):
                try:
                    await ws.send_str(self._payload())
                except Exception:
                    pass

        async def edit_page(request):
            if not self._editor_ok(request):
                return web.Response(status=403, text="Open the editor from the Phone Deck window (Edit buttons).")
            return web.Response(text=read_page(EDIT_FILE), content_type="text/html",
                                headers={"Cache-Control": "no-store"})

        async def api_deck(request):
            if not self._editor_ok(request, header_only=True):
                return web.Response(status=403)
            if request.method == "GET":
                deck, err = load_deck()
                try:
                    mtime = os.path.getmtime(CONFIG)
                except OSError:
                    mtime = None
                return web.json_response({"deck": deck, "error": err, "mtime": mtime, "default": DEFAULT_DECK,
                                          "rules": editor_rules(), "test": self.test})
            try:
                body = await request.json()
                deck = clean_deck(body.get("deck"))
            except (ValueError, AttributeError) as e:
                return web.json_response({"error": str(e) or "not valid JSON"}, status=400)
            try:
                current = os.path.getmtime(CONFIG)
            except OSError:
                current = None
            base = body.get("base")
            if not body.get("force") and base is not None and current is not None and abs(current - base) > 1e-6:
                return web.json_response({"error": "deck.json was changed outside the editor", "mtime": current},
                                         status=409)
            try:
                mtime = save_deck(deck)
            except OSError as e:
                return web.json_response({"error": f"couldn't save deck.json: {e}"}, status=500)
            if self._reload():
                await broadcast_deck()
            return web.json_response({"mtime": mtime})

        async def api_try(request):
            if not self._editor_ok(request, header_only=True):
                return web.Response(status=403)
            try:
                action = (await request.json()).get("action")
                if not isinstance(action, dict):
                    raise ValueError
            except (ValueError, AttributeError):
                return web.json_response({"error": "no action"}, status=400)
            try:
                await asyncio.get_running_loop().run_in_executor(None, self.actions.do, action)
            except Exception as e:
                return web.json_response({"error": str(e)})
            return web.json_response({"ok": True, "test": self.test})

        app = web.Application(client_max_size=256 * 1024)
        app.router.add_get("/", index)
        app.router.add_get("/ws", ws_handler)
        app.router.add_post("/notify", notify)
        app.router.add_get("/edit", edit_page)
        app.router.add_get("/api/deck", api_deck)
        app.router.add_put("/api/deck", api_deck)
        app.router.add_post("/api/try", api_try)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, "0.0.0.0", self.port)
        self._reload()
        try:
            self.stats = PcStats()
        except Exception as e:  # psutil missing: the Stats tab says so
            self.stats = None
            self._emit("log", f"Stats tab off: {e}")
        from aiohttp import ClientSession
        session = ClientSession()
        try:
            await site.start()
            self._emit("log", f"Listening on {self.url}")
            while not self._halt.is_set():
                await asyncio.sleep(0.5)
                if self.watching and time.time() >= self.stats_due:
                    self.stats_due = time.time() + 1.5
                    await self._send_stats(session)
                if self._reload():  # deck.json changed: push it to every phone
                    for ws in list(self.clients):
                        try:
                            await ws.send_str(self._payload())
                        except Exception:
                            pass
        finally:
            await session.close()
            for ws in list(self.clients):
                try:
                    await ws.close()
                except Exception:
                    pass
            await runner.cleanup()


def parse_notify(body, query):
    """Turn a /notify request into (kind, title, text).

    The body can be a Claude Code hook's JSON (piped in by the hook command),
    or plain text. ?kind=done|attention|info and ?title= override.
    """
    kind, title, text = "info", "Phone Deck", (body or "").strip()
    try:
        d = json.loads(body) if body and body.lstrip().startswith("{") else None
    except ValueError:
        d = None
    if isinstance(d, dict):
        event = d.get("hook_event_name")
        folder = str(d.get("cwd", "")).replace("\\", "/").rstrip("/").split("/")[-1]
        if event == "Stop":
            kind, title, text = "done", "Claude Code is done", folder
        elif event == "Notification":
            kind, title = "attention", "Claude Code needs you"
            text = str(d.get("message") or folder)
        else:
            text = str(d.get("message", ""))
    kind = query.get("kind", kind)
    if kind not in ("done", "attention", "info"):
        kind = "info"
    return kind, query.get("title", title), text


def hook_command(port=DEFAULT_PORT):
    """Shell command for a Claude Code hook: forwards the hook's JSON to the deck.
    `|| true` keeps Claude Code happy when the deck isn't running."""
    return f"curl -s -m 3 --data-binary @- http://127.0.0.1:{port}/notify || true"


def claude_hooks(port=DEFAULT_PORT):
    entry = [{"hooks": [{"type": "command", "command": hook_command(port)}]}]
    return {"hooks": {"Stop": entry, "Notification": entry}}


def install_claude_hooks(port=DEFAULT_PORT):
    """Add the deck's Stop + Notification hooks to ~/.claude/settings.json.

    Keeps every existing setting and hook, backs the file up first, and does
    nothing for an event that already has the deck's hook. Returns what it did.
    """
    path = os.path.join(os.path.expanduser("~"), ".claude", "settings.json")
    settings = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            raw = f.read()
        settings = json.loads(raw) if raw.strip() else {}  # ValueError if the file is broken: leave it alone
        if not isinstance(settings, dict):
            raise ValueError("settings.json isn't a JSON object")
        with open(path + ".bak", "w", encoding="utf-8") as f:
            f.write(raw)
    hooks = settings.setdefault("hooks", {})
    added = []
    for event in ("Stop", "Notification"):
        groups = hooks.setdefault(event, [])
        if "/notify" in json.dumps(groups) and str(port) in json.dumps(groups):
            continue
        groups.append({"hooks": [{"type": "command", "command": hook_command(port)}]})
        added.append(event)
    if added:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
    return path, added


def missing_packages(test=False):
    missing = []
    try:
        import aiohttp  # noqa: F401
    except ImportError:
        missing.append("aiohttp")
    try:
        import psutil  # noqa: F401
    except ImportError:
        missing.append("psutil")
    if not test:
        try:
            import pynput  # noqa: F401
        except ImportError:
            missing.append("pynput")
    return missing


# ---------------------------------------------------------------- terminal mode
def main():
    ap = argparse.ArgumentParser(description="Phone Stream Deck (terminal mode)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--test", action="store_true", help="print actions instead of doing them")
    ap.add_argument("--new-key", action="store_true", help="make a new secret link")
    ap.add_argument("--claude-hooks", action="store_true",
                    help="print the Claude Code hook settings that buzz the phone, then exit")
    args = ap.parse_args()
    if args.claude_hooks:
        print(json.dumps(claude_hooks(args.port), indent=2))
        return

    missing = missing_packages(args.test)
    if missing:
        sys.exit(f"Missing {', '.join(missing)}. Run:  python -m pip install {' '.join(missing)}")
    if args.new_key:
        get_key(new=True)

    done = threading.Event()

    def on_event(kind, data):
        if kind == "log":
            print(data)
        elif kind == "press":
            mark = "ok" if data["ok"] else f"FAILED: {data['error']}"
            extra = f"  {json.dumps(data.get('action'))}" if args.test and data["ok"] else ""
            print(f"Pressed: {data['label']} ({mark}){extra}")
        elif kind == "stopped":
            if data:
                print(data)
            done.set()

    server = DeckServer(args.port, args.test, on_event)
    print("=" * 60)
    print("  Phone Deck running" + ("  (TEST mode)" if args.test else ""))
    print(f"  On the phone, open:\n  {server.url}")
    print(f"  Or open sohan.website/deck and enter {lan_ip()} + key {server.key}")
    print(f"  Buttons: {CONFIG}")
    print("  Ctrl+C to quit.")
    print("=" * 60)
    server.start()
    try:
        while not done.wait(0.5):
            pass
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    main()
