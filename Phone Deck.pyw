"""
Phone Deck: the window app. Double-click this file (or PhoneDeck.exe) to start
the deck server with no terminal. It shows the link for the phone, the buttons
pressed, and settings like "Start with Windows".
"""
import json
import math
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import time
import webbrowser
from tkinter import font as tkfont
from tkinter import messagebox

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phone_deck as pd  # noqa: E402
import updater  # noqa: E402

WEBSITE = "sohan.website/deck"
APP_NAME = "Phone Deck"
ICON_FILE = os.path.join(pd.BUNDLE, "icon.ico")
SETTINGS = os.path.join(pd.DATA, "settings.txt")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Same palette as the phone page and sohan.website/deck.
BG, CARD, FIELD, EDGE, RAISED = "#0b0d10", "#151a21", "#0e1217", "#232b35", "#1f2630"
INK, SUB, MUTED = "#f0f3f5", "#8d99a8", "#5b6675"
ACCENT, ACCENT_HI, GOOD, BAD, WARN = "#3d8bfd", "#5aa2ff", "#30c46c", "#e5484d", "#f5a524"
if sys.platform == "win32":
    FONT, SEMI, MONO = "Segoe UI", "Segoe UI Semibold", "Consolas"
else:  # previews on Linux/macOS
    FONT, SEMI, MONO = "Inter", "Inter Semi Bold", "DejaVu Sans Mono"

# ---------------------------------------------------------------- settings + shortcuts
def load_settings():
    s = {"test": "0"}
    try:
        with open(SETTINGS) as f:
            for line in f:
                if "=" in line:
                    k, v = line.strip().split("=", 1)
                    s[k] = v
    except OSError:
        pass
    return s


def save_settings(s):
    with open(SETTINGS, "w") as f:
        for k, v in s.items():
            f.write(f"{k}={v}\n")


def launch_target():
    """(program, arguments) that start this app without a console window."""
    if getattr(sys, "frozen", False):
        return sys.executable, ""
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(pyw):
        exe = pyw
    return exe, f'"{os.path.abspath(__file__)}"'


def startup_dir():
    return os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")


def startup_link():
    return os.path.join(startup_dir(), f"{APP_NAME}.lnk")


def make_shortcut(where, extra_args=""):
    """Create a .lnk with PowerShell. where: 'desktop' or a full .lnk path."""
    target, args = launch_target()
    args = (args + " " + extra_args).strip()

    def q(s):
        return "'" + str(s).replace("'", "''") + "'"

    if where == "desktop":
        path_expr = f"(Join-Path ([Environment]::GetFolderPath('Desktop')) {q(APP_NAME + '.lnk')})"
    else:
        path_expr = q(where)
    icon = ICON_FILE if os.path.exists(ICON_FILE) else target
    ps = (
        f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({path_expr});"
        f"$s.TargetPath={q(target)};$s.Arguments={q(args)};"
        f"$s.WorkingDirectory={q(os.path.dirname(os.path.abspath(sys.argv[0])))};"
        f"$s.IconLocation={q(icon)};$s.Description={q('Phone Deck: phone as a Stream Deck')};$s.Save()"
    )
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "PowerShell could not create the shortcut")


def open_path(path):
    if hasattr(os, "startfile"):
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])


def clean_notes(text, limit=700):
    """Release notes (Markdown) as plain text for the update popup."""
    out, blank = [], False
    for line in (text or "").replace("\r", "").split("\n"):
        line = line.replace("**", "").replace("`", "").rstrip()
        if line.lstrip().startswith(("- ", "* ")):
            line = "\u2022  " + line.lstrip()[2:]
        if not line.strip():
            blank = bool(out)
            continue
        if blank:
            out.append("")
        out.append(line.lstrip("# "))
        blank = False
    text = "\n".join(out)
    if len(text) > limit:
        text = text[:limit].rsplit("\n", 1)[0] + "\n..."
    return text


# ---------------------------------------------------------------- drawing helpers
S = 1.0  # screen scale (1.0 at 96 dpi), set in main()


def px(n):
    return int(round(n * S))


def mix(a, b, t):
    """Blend two #rrggbb colors: t=0 gives a, t=1 gives b."""
    a, b = a.lstrip("#"), b.lstrip("#")
    ca = [int(a[i:i + 2], 16) for i in (0, 2, 4)]
    cb = [int(b[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


def safe_color(c, default="#444444"):
    c = str(c).strip()
    if len(c) == 4 and c.startswith("#"):
        c = "#" + "".join(ch * 2 for ch in c[1:])
    try:
        int(c[1:], 16)
        return c.lower() if len(c) == 7 and c.startswith("#") else default
    except ValueError:
        return default


def text_on(color):
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return "#10151b" if (0.299 * r + 0.587 * g + 0.114 * b) > 170 else "#ffffff"


def round_rect(canvas, x1, y1, x2, y2, r, **kw):
    """A rectangle with rounded corners (r up to half the height makes a pill)."""
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    steps = max(2, int(r / 2))
    pts = []
    for cx, cy, start in ((x2 - r, y1 + r, -90), (x2 - r, y2 - r, 0), (x1 + r, y2 - r, 90), (x1 + r, y1 + r, 180)):
        for i in range(steps + 1):
            a = math.radians(start + 90 * i / steps)
            pts += [cx + r * math.cos(a), cy + r * math.sin(a)]
    return canvas.create_polygon(pts, **kw)


# ---------------------------------------------------------------- motion
# Every animation in the window uses these. Durations in ms.
FRAME = 16
DUR_HOVER = 150      # hover color, press shrink
DUR_STATUS = 150     # status badge color
DUR_TOGGLE = 200     # switch knob moving in place
DUR_FLASH = 260      # a deck button fading back after a press
DUR_POPUP_IN = 200   # update popup fading in
DUR_POPUP_OUT = 150  # ...and out: shorter and quieter
PRESS_SCALE = 0.96
EASE = (0.25, 0.1, 0.25, 1)
EASE_OUT = (0.32, 0.72, 0, 1)
EASE_IN = (0.55, 0, 1, 0.45)
EASE_IN_OUT = (0.77, 0, 0.175, 1)
MOTION = True  # set in main(): off when Windows' "Animation effects" setting is off


def bezier(curve, t):
    """CSS cubic-bezier(x1, y1, x2, y2) at time fraction t."""
    x1, y1, x2, y2 = curve
    if t <= 0 or t >= 1:
        return min(1.0, max(0.0, t))

    def axis(a, b, s):
        return 3 * (1 - s) ** 2 * s * a + 3 * (1 - s) * s * s * b + s ** 3

    lo, hi, s = 0.0, 1.0, t
    for _ in range(20):  # bisection: x(s) is monotonic
        if axis(x1, x2, s) < t:
            lo = s
        else:
            hi = s
        s = (lo + hi) / 2
    return axis(y1, y2, s)


def motion_enabled():
    """False when the person turned animations off (Windows: Settings > Accessibility > Animation effects)."""
    if os.environ.get("PHONEDECK_REDUCED_MOTION") == "1":
        return False
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        on = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)  # SPI_GETCLIENTAREAANIMATION
        return bool(on.value)
    except Exception:
        return True


class Tween:
    """One animated number. to() can be called mid-animation: it carries on from where it is."""

    def __init__(self, widget, value, on_frame):
        self.widget, self.value, self.on_frame, self.job = widget, float(value), on_frame, None

    def cancel(self):
        if self.job:
            try:
                self.widget.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None

    def set(self, value):
        self.cancel()
        self.value = float(value)
        self.on_frame(self.value)

    def to(self, goal, dur, curve, done=None):
        self.cancel()
        start = self.value
        if not MOTION or dur <= 0 or start == goal:
            self.set(goal)
            if done:
                done()
            return
        t0 = time.perf_counter()

        def step():
            f = min(1.0, (time.perf_counter() - t0) * 1000 / dur)
            self.value = start + (goal - start) * bezier(curve, f)
            try:
                self.on_frame(self.value)
            except tk.TclError:  # widget destroyed mid-animation
                self.job = None
                return
            if f < 1:
                self.job = self.widget.after(FRAME, step)
            else:
                self.job = None
                if done:
                    done()
        step()


class Card(tk.Canvas):
    """A rounded panel. Put widgets in .inner. expand=True fills the height it's given."""

    def __init__(self, parent, fill=CARD, outline=EDGE, pad=16, radius=14, expand=False, fit_width=False):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0)
        self.fill, self.outline, self.pad, self.radius, self.expand = fill, outline, px(pad), px(radius), expand
        self.fit_width = fit_width
        self.inner = tk.Frame(self, bg=fill)
        self.win = self.create_window(self.pad, self.pad, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._fit)
        self.bind("<Configure>", self._draw)

    def _fit(self, _e=None):
        if not self.expand:
            self.configure(height=self.inner.winfo_reqheight() + 2 * self.pad)
        if self.fit_width:
            self.configure(width=self.inner.winfo_reqwidth() + 2 * self.pad)

    def _draw(self, _e=None):
        w, h = self.winfo_width(), self.winfo_height()
        self.delete("bg")
        round_rect(self, 1, 1, w - 2, h - 2, self.radius, fill=self.fill, outline=self.outline, tags="bg")
        self.tag_lower("bg")
        self.itemconfigure(self.win, width=max(1, w - 2 * self.pad))
        if self.expand:
            self.itemconfigure(self.win, height=max(1, h - 2 * self.pad))

    def set_fill(self, fill):
        self.fill = fill
        self.inner.configure(bg=fill)
        for w in self.inner.winfo_children():
            try:
                w.configure(bg=fill)
            except tk.TclError:
                pass
        self._draw()


class Btn(tk.Canvas):
    """A rounded button. kind: primary, ghost, quiet, tab, tab-on."""
    STYLES = {
        "primary": (ACCENT, ACCENT_HI, "#ffffff"),
        "ghost": (RAISED, "#2a333f", INK),
        "quiet": (None, RAISED, SUB),
        "tab": (None, RAISED, SUB),
        "tab-on": ("#1c3557", "#22406a", "#cfe2ff"),
    }

    def __init__(self, parent, text, cmd, kind="ghost", small=False):
        self.bgc = parent["bg"]
        self.font = tkfont.Font(family=SEMI, size=9 if small else 10)
        self.small, self.cmd, self.text, self.kind = small, cmd, text, kind
        self.enabled = True
        super().__init__(parent, bg=self.bgc, highlightthickness=0, bd=0, cursor="hand2",
                         height=px(32 if small else 36))
        self.hov = Tween(self, 0, lambda v: self.draw())
        self.prs = Tween(self, 0, lambda v: self.draw())
        self.set_text(text)
        self.bind("<Enter>", lambda e: self.enabled and self.hov.to(1, DUR_HOVER, EASE))
        self.bind("<Leave>", lambda e: (self.hov.to(0, DUR_HOVER, EASE), self.prs.to(0, DUR_HOVER, EASE_OUT)))
        self.bind("<ButtonPress-1>", lambda e: self.enabled and self.prs.to(1, DUR_HOVER, EASE_OUT))
        self.bind("<ButtonRelease-1>", self._release)

    def set_text(self, text):
        self.text = text
        self.configure(width=self.font.measure(text) + px(22 if self.small else 30))
        self.draw()

    def set_enabled(self, on):
        self.enabled = on
        self.configure(cursor="hand2" if on else "arrow")
        if not on:
            self.hov.set(0)
            self.prs.set(0)
        self.draw()

    def _release(self, e):
        self.prs.to(0, DUR_HOVER, EASE_OUT)
        inside = 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height()
        if inside and self.enabled and self.cmd:
            self.cmd()

    def draw(self):
        base, hov, fg = self.STYLES[self.kind]
        fill = mix(base or self.bgc, hov, self.hov.value)
        w, h = int(self["width"]), int(self["height"])
        dx = w * (1 - PRESS_SCALE) / 2 * self.prs.value
        dy = h * (1 - PRESS_SCALE) / 2 * self.prs.value
        self.delete("all")
        round_rect(self, dx, dy, w - 1 - dx, h - 1 - dy, px(8 if self.small else 10), fill=fill, outline="")
        self.create_text(w / 2, h / 2, text=self.text, fill=fg if self.enabled else MUTED, font=self.font)


class Toggle(tk.Canvas):
    """An on/off switch bound to a BooleanVar; cmd runs after each flip."""

    def __init__(self, parent, var, cmd):
        self.var, self.cmd = var, cmd
        self.w, self.h = px(40), px(22)
        super().__init__(parent, width=self.w, height=self.h, bg=parent["bg"], highlightthickness=0,
                         bd=0, cursor="hand2")
        self.pos = Tween(self, 1.0 if var.get() else 0.0, lambda v: self.draw())
        self.draw()
        self.bind("<Button-1>", self.flip)

    def flip(self, _e=None):
        # The knob moves on this frame; the work (which can block for a moment, like restarting
        # the server) runs when it lands. Flipping back mid-way cancels the first run.
        self.var.set(not self.var.get())
        self.sync(done=self.cmd)

    def sync(self, done=None):
        self.pos.to(1.0 if self.var.get() else 0.0, DUR_TOGGLE, EASE_IN_OUT, done=done)

    def draw(self):
        self.delete("all")
        w, h, p, v = self.w, self.h, px(3), self.pos.value
        round_rect(self, 0, 0, w - 1, h - 1, h / 2, fill=mix("#2a323d", ACCENT, v), outline="")
        d = h - 2 * p
        x = p + (w - 2 * p - d) * v
        self.create_oval(x, p, x + d, p + d, fill="#ffffff", outline="")


class Pill(tk.Canvas):
    """The status badge: a colored dot and text on a tinted pill. Color changes fade."""

    def __init__(self, parent):
        self.font = tkfont.Font(family=SEMI, size=9)
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, height=px(28))
        self.text, self.old, self.new = "", SUB, SUB
        self.fade = Tween(self, 1, lambda v: self.draw())
        self.set("Starting...", SUB)

    def set(self, text, color):
        self.text = text
        self.configure(width=self.font.measure(text) + px(40))
        if color != self.new:
            self.old, self.new = mix(self.old, self.new, self.fade.value), color
            self.fade.value = 0
            self.fade.to(1, DUR_STATUS, EASE)
        else:
            self.draw()

    def draw(self):
        color = mix(self.old, self.new, self.fade.value)
        w, h = int(self["width"]), int(self["height"])
        self.delete("all")
        round_rect(self, 0, 0, w - 1, h - 1, h / 2, fill=mix(color, BG, 0.84), outline=mix(color, BG, 0.65))
        r = px(4)
        self.create_oval(px(14) - r, h / 2 - r, px(14) + r, h / 2 + r, fill=color, outline="")
        self.create_text(px(26), h / 2, text=self.text, fill=mix(color, "#ffffff", 0.35), font=self.font, anchor="w")


class DeckPreview(tk.Canvas):
    """A live picture of one page of the deck. flash() lights a button up on the same frame, then fades it back."""

    def __init__(self, parent):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0)
        self.buttons, self.message = [], ""
        self.glow = {}  # button index -> (Tween, ok)
        self.fonts = [tkfont.Font(family=SEMI, size=n) for n in (10, 9, 8, 7)]
        self.bind("<Configure>", lambda e: self.draw())

    def fit_font(self, label, width):
        """The biggest font that fits each word of the label on one line."""
        words = label.split() or [label]
        for f in self.fonts:
            if max(f.measure(w) for w in words) <= width:
                return f
        return self.fonts[-1]

    def show(self, buttons, message=""):
        for tw, _ in self.glow.values():
            tw.cancel()
        self.glow = {}
        self.buttons, self.message = buttons, message
        self.draw()

    def flash(self, index, ok=True):
        old = self.glow.get(index)
        tw = old[0] if old else Tween(self, 0, lambda v: self.draw())
        self.glow[index] = (tw, ok)
        tw.set(1)
        if MOTION:
            tw.to(0, DUR_FLASH, EASE_OUT)
        else:  # animations off: same signal, no fade
            tw.job = self.after(DUR_FLASH, lambda: tw.set(0))

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 20 or h < 20:
            return
        if self.message or not self.buttons:
            self.create_text(w / 2, h / 2, text=self.message or "This page has no buttons yet.",
                             fill=BAD if self.message else SUB, font=(FONT, 10), width=w - px(40), justify="center")
            return
        n, gap = len(self.buttons), px(10)
        best = None
        for cols in range(1, n + 1):
            rows = -(-n // cols)
            cw, ch = (w - gap * (cols - 1)) / cols, (h - gap * (rows - 1)) / rows
            score = min(cw, ch * 1.25)
            if best is None or score > best[0]:
                best = (score, cols, cw, min(ch, cw * 1.1))
        _, cols, cw, ch = best
        rows = -(-n // cols)
        top = (h - (ch * rows + gap * (rows - 1))) / 2
        for i, b in enumerate(self.buttons):
            r, c = divmod(i, cols)
            x, y = c * (cw + gap), top + r * (ch + gap)
            color = safe_color(b.get("color"))
            tw, ok = self.glow.get(i, (None, True))
            g = tw.value if tw else 0.0
            fill = mix(color, "#ffffff", 0.35 * g)
            round_rect(self, x, y + px(3), x + cw, y + ch, px(12), fill=mix(color, "#000000", 0.45), outline="")
            round_rect(self, x, y, x + cw, y + ch - px(2), px(12), fill=fill,
                       outline=mix(fill, "#ffffff" if ok else BAD, g) if g > 0.02 else "", width=px(2))
            self.create_text(x + cw / 2, y + ch / 2, text=b.get("label", "?"), fill=text_on(fill),
                             font=self.fit_font(b.get("label", "?"), cw - px(14)), width=cw - px(14),
                             justify="center")


# ---------------------------------------------------------------- window
class App:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.server = None
        self.settings = load_settings()
        self.clients = 0
        self.presses = 0
        self.started_at = None
        self.deck = None
        self.deck_mtime = None
        self.page = 0
        self.checking, self.checking_shown = False, None

        root.title(APP_NAME)
        root.configure(bg=BG)
        root.geometry(f"{px(980)}x{px(720)}")
        root.minsize(px(880), px(660))
        if os.path.exists(ICON_FILE):
            try:
                root.iconbitmap(ICON_FILE)
            except tk.TclError:
                pass
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self.build()
        dark_title_bar(root)
        root.after(100, self.poll)
        root.after(50, self.boot)
        root.after(200, self.tick)
        root.after(1500, self.refresh_startup_link)
        if "--minimized" in sys.argv:
            root.iconify()

    # -- ui helpers
    def label(self, parent, text="", size=10, color=INK, bold=False, font=None, **kw):
        fam = font or (SEMI if bold else FONT)
        return tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=(fam, size), **kw)

    def wrapping(self, parent, text, size=10, color=INK):
        """A label that wraps to whatever width it gets."""
        lbl = self.label(parent, text, size, color, anchor="w", justify="left")
        lbl.bind("<Configure>", lambda e: lbl.configure(wraplength=max(50, e.width - 4)))
        return lbl

    def eyebrow(self, parent, text):
        return self.label(parent, text.upper(), 8, SUB, bold=True)

    def button(self, parent, text, cmd, primary=False, kind=None, small=False):
        return Btn(parent, text, cmd, kind or ("primary" if primary else "ghost"), small)

    def build(self):
        r = self.root
        outer = tk.Frame(r, bg=BG)
        outer.pack(fill="both", expand=True, padx=px(22), pady=(px(18), px(16)))

        # header: logo, name, status, version
        head = tk.Frame(outer, bg=BG)
        head.pack(fill="x", pady=(0, px(16)))
        logo = tk.Canvas(head, width=px(44), height=px(44), bg=BG, highlightthickness=0)
        round_rect(logo, 0, 0, px(43), px(43), px(12), fill=CARD, outline=EDGE)
        cols = [ACCENT, GOOD, "#8e44ad", WARN, ACCENT, BAD, GOOD, "#8e44ad", ACCENT]
        for i, c in enumerate(cols):
            y, x = divmod(i, 3)
            x0, y0 = px(9) + x * px(9), px(9) + y * px(9)
            round_rect(logo, x0, y0, x0 + px(7), y0 + px(7), px(1), fill=c, outline="")
        logo.pack(side="left")
        names = tk.Frame(head, bg=BG)
        names.pack(side="left", padx=(px(12), 0))
        self.label(names, "Phone Deck", 17, bold=True).pack(anchor="w")
        self.label(names, "Your phone as a Stream Deck", 9, SUB).pack(anchor="w")
        right = tk.Frame(head, bg=BG)
        right.pack(side="right")
        self.upd_btn = self.button(right, "Check for updates", lambda: self.check_updates(manual=True),
                                   kind="quiet", small=True)
        self.upd_btn.pack(side="right")
        self.label(right, f"v{pd.VERSION}", 9, MUTED).pack(side="right", padx=(0, px(4)))
        self.pill = Pill(right)
        self.pill.pack(side="right", padx=(0, px(14)))

        self.label(outer, "Phone can't connect? Use the same Wi-Fi, and allow Phone Deck through Windows Firewall "
                          "on Private networks.", 8, MUTED).pack(side="bottom", anchor="w", pady=(px(12), 0))
        body = tk.Frame(outer, bg=BG)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=11, uniform="col")
        body.columnconfigure(1, weight=9, uniform="col")
        body.rowconfigure(0, weight=1)
        left = tk.Frame(body, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, px(8)))
        rightc = tk.Frame(body, bg=BG)
        rightc.grid(row=0, column=1, sticky="nsew", padx=(px(8), 0))

        # connect card
        c = Card(left, pad=18)
        c.pack(fill="x")
        ci = c.inner
        self.eyebrow(ci, "Connect your phone").pack(anchor="w")
        line = tk.Frame(ci, bg=CARD)
        line.pack(anchor="w", pady=(px(6), px(12)))
        self.label(line, "On the phone, open ", 10, INK).pack(side="left")
        self.label(line, WEBSITE, 10, ACCENT_HI, bold=True).pack(side="left")
        self.label(line, " and enter:", 10, INK).pack(side="left")
        fields = tk.Frame(ci, bg=CARD)
        fields.pack(fill="x")
        fields.columnconfigure(0, weight=1, uniform="f")
        fields.columnconfigure(1, weight=1, uniform="f")
        self.ip_lbl = self.field(fields, 0, "PC address", INK, self.copy_ip)
        self.key_lbl = self.field(fields, 1, "Key", ACCENT_HI, self.copy_key)
        row = tk.Frame(ci, bg=CARD)
        row.pack(fill="x", pady=(px(12), 0))
        self.button(row, "Copy link", self.copy_link, small=True).pack(side="right")
        self.label(row, "Or open", 9, SUB).pack(side="left")
        self.url_lbl = self.label(row, "...", 9, SUB, font=MONO, anchor="w")
        self.url_lbl.pack(side="left", fill="x", expand=True, padx=(px(6), px(8)))

        # deck preview card
        d = Card(left, pad=18, expand=True)
        d.pack(fill="both", expand=True, pady=(px(14), 0))
        di = d.inner
        dh = tk.Frame(di, bg=CARD)
        dh.pack(fill="x")
        self.eyebrow(dh, "Your buttons").pack(side="left")
        self.button(dh, "Edit buttons", self.edit_deck, primary=True, small=True).pack(side="right")
        self.tabs = tk.Frame(di, bg=CARD)
        self.tabs.pack(fill="x", pady=(px(8), px(10)))
        self.preview = DeckPreview(di)
        self.preview.pack(fill="both", expand=True)
        self.label(di, "Lights up when you press a button on the phone. Edit buttons opens the editor in your browser.",
                   8, MUTED).pack(anchor="w", pady=(px(10), 0))

        # metrics
        m = tk.Frame(rightc, bg=BG)
        m.pack(fill="x")
        self.metrics = {}
        for i, (key, name) in enumerate((("phones", "Phones"), ("presses", "Presses"), ("uptime", "Running for"))):
            m.columnconfigure(i, weight=1, uniform="m")
            mc = Card(m, pad=12, radius=12)
            mc.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else px(5), 0 if i == 2 else px(5)))
            self.label(mc.inner, name, 8, SUB).pack(anchor="w")
            self.metrics[key] = self.label(mc.inner, "0", 16, INK, bold=True)
            self.metrics[key].pack(anchor="w")

        # settings
        sc = Card(rightc, pad=16)
        sc.pack(fill="x", pady=(px(12), 0))
        si = sc.inner
        self.eyebrow(si, "Settings").pack(anchor="w", pady=(0, px(4)))
        self.test_var = tk.BooleanVar(value=self.settings.get("test") == "1")
        self.setting(si, "Test mode", "Log presses without pressing keys", self.test_var, self.toggle_test)
        if sys.platform == "win32":
            self.boot_var = tk.BooleanVar(value=os.path.exists(startup_link()))
            self.boot_toggle = self.setting(si, "Start with Windows", "Opens minimized when you sign in", self.boot_var,
                         self.toggle_boot)
        if sys.platform == "win32" and not getattr(sys, "frozen", False):  # the installer makes these
            self.setting(si, "Desktop shortcut", "Put Phone Deck on your desktop", None, None,
                         button=("Create", self.desktop_shortcut))
        br = tk.Frame(si, bg=CARD)
        br.pack(fill="x", pady=(px(10), 0))
        self.toggle_btn = self.button(br, "Stop server", self.toggle, small=True)
        self.toggle_btn.pack(side="left")
        self.button(br, "New key", self.new_key, small=True).pack(side="left", padx=(px(6), 0))
        self.button(br, "Open folder", lambda: open_path(pd.DATA), small=True).pack(side="left", padx=(px(6), 0))

        # Claude Code
        cc = Card(rightc, pad=16)
        cc.pack(fill="x", pady=(px(12), 0))
        cci = cc.inner
        self.eyebrow(cci, "Claude Code").pack(anchor="w")
        self.wrapping(cci, "Buzz the phone when Claude Code finishes a task or needs your answer.", 10,
                      INK).pack(fill="x", pady=(px(4), px(10)))
        cr = tk.Frame(cci, bg=CARD)
        cr.pack(fill="x")
        self.button(cr, "Add to Claude Code", self.add_claude_hooks, small=True).pack(side="left")
        self.button(cr, "Copy hook", self.copy_hooks, small=True).pack(side="left", padx=(px(6), 0))
        self.button(cr, "Test buzz", self.test_buzz, small=True).pack(side="left", padx=(px(6), 0))

        # activity
        ac = Card(rightc, pad=14, expand=True)
        ac.pack(fill="both", expand=True, pady=(px(12), 0))
        ai = ac.inner
        self.eyebrow(ai, "Activity").pack(anchor="w", padx=(px(2), 0))
        self.log = tk.Text(ai, bg=CARD, fg=INK, bd=0, highlightthickness=0, font=(FONT, 9), wrap="word",
                           padx=px(2), pady=px(6), state="disabled", height=4, spacing1=px(2), spacing3=px(2),
                           cursor="arrow")
        self.log.pack(fill="both", expand=True)
        self.log.tag_config("time", foreground=MUTED, font=(MONO, 8))
        self.log.tag_config("ok", foreground=GOOD)
        self.log.tag_config("bad", foreground="#ff8a8d")
        self.log.tag_config("dim", foreground=SUB)


    def field(self, parent, col, name, color, on_click):
        """A clickable tile showing a value (address or key); click copies it."""
        f = Card(parent, fill=FIELD, outline="#1d242d", pad=12, radius=12)
        f.grid(row=0, column=col, sticky="ew", padx=(0, px(6)) if col == 0 else (px(6), 0))
        top = tk.Frame(f.inner, bg=FIELD)
        top.pack(fill="x")
        name_lbl = self.label(top, name.upper(), 8, SUB, bold=True)
        name_lbl.pack(side="left")
        hint = self.label(top, "Click to copy", 8, FIELD)
        hint.pack(side="right")
        val = self.label(f.inner, "...", 17, color, font=MONO)
        val.pack(anchor="w", pady=(px(4), 0))

        copied = [False]

        def paint(v):
            bg = mix(FIELD, "#121820", v)
            f.fill = bg
            f._draw()
            for w in (f.inner, top, name_lbl, val):
                w.configure(bg=bg)
            hint.configure(bg=bg, fg=GOOD if copied[0] else mix(bg, MUTED, v))

        glow = Tween(f, 0, paint)

        def enter(_e):
            glow.to(1, DUR_HOVER, EASE)

        def leave(_e):
            if f.winfo_containing(*f.winfo_pointerxy()) in (f, f.inner, top, name_lbl, val, hint):
                return
            glow.to(0, DUR_HOVER, EASE)

        def reset_hint():
            copied[0] = False
            hint.configure(text="Click to copy")
            paint(glow.value)

        def click(_e):
            if on_click():
                copied[0] = True
                hint.configure(text="Copied \u2713", fg=GOOD)
                f.after(1400, reset_hint)

        for w in (f, f.inner, top, name_lbl, val, hint):
            w.configure(cursor="hand2")
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)
            w.bind("<Button-1>", click)
        return val

    def setting(self, parent, title, desc, var, cmd, button=None):
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", pady=px(6))
        text = tk.Frame(row, bg=CARD)
        text.pack(side="left", fill="x", expand=True)
        self.label(text, title, 10, INK, bold=True).pack(anchor="w")
        self.label(text, desc, 9, SUB).pack(anchor="w")
        if button:
            t = self.button(row, button[0], button[1], small=True)
        else:
            t = Toggle(row, var, cmd)
            for w in [row, text, *text.winfo_children()]:  # the whole row is the target, not just the switch
                w.configure(cursor="hand2")
                w.bind("<Button-1>", t.flip)
        t.pack(side="right")
        return t

    # -- deck preview
    def load_preview(self, force=False):
        try:
            m = os.path.getmtime(pd.CONFIG)
        except OSError:
            m = None
        if not force and m == self.deck_mtime:
            return
        self.deck_mtime = m
        deck, err = pd.load_deck()
        if deck is None:
            self.deck = None
            self.preview.show([], err)
            self.draw_tabs()
            return
        self.deck = pd.public_deck(deck)
        self.page = min(self.page, max(0, len(self.deck["pages"]) - 1))
        self.show_page(self.page)

    def show_page(self, i):
        self.page = i
        pages = self.deck["pages"] if self.deck else []
        self.preview.show(pages[i]["buttons"] if pages else [], "" if pages else "deck.json has no pages.")
        self.draw_tabs()

    def draw_tabs(self):
        for w in self.tabs.winfo_children():
            w.destroy()
        pages = self.deck["pages"] if self.deck else []
        for i, p in enumerate(pages):
            Btn(self.tabs, p["name"], lambda i=i: self.show_page(i), "tab-on" if i == self.page else "tab",
                small=True).pack(side="left", padx=(0, px(4)))

    def flash_press(self, label, ok):
        if not self.deck:
            return
        for pi, p in enumerate(self.deck["pages"]):
            for bi, b in enumerate(p["buttons"]):
                if b["label"] == label:
                    if pi != self.page:
                        self.show_page(pi)
                    self.preview.flash(bi, ok)
                    return

    # -- logging
    def write(self, text, tag=None):
        self.log.configure(state="normal")
        self.log.insert("end", time.strftime("%H:%M  "), "time")
        self.log.insert("end", text + "\n", tag)
        lines = int(self.log.index("end-1c").split(".")[0])
        if lines > 300:
            self.log.delete("1.0", f"{lines - 300}.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def set_status(self, text, color):
        self.pill.set(text, color)

    def refresh_status(self):
        self.metrics["phones"].configure(text=str(self.clients))
        if not self.server:
            self.set_status("Stopped", SUB)
            return
        n = self.clients
        if n:
            text = f"{n} phone{'s' if n != 1 else ''} connected"
        else:
            text = "Waiting for a phone"
        if self.server.test:
            text += " \u00b7 test mode"
        self.set_status(text, GOOD if n else (WARN if self.server.test else ACCENT))

    def tick(self):
        """Once a second: uptime, and pick up deck.json edits for the preview."""
        if self.started_at:
            secs = int(time.time() - self.started_at)
            h, rem = divmod(secs, 3600)
            text = f"{h}h {rem // 60}m" if h else (f"{rem // 60}m" if secs >= 60 else f"{secs}s")
        else:
            text = "\u2013"
        self.metrics["uptime"].configure(text=text)
        self.load_preview()
        self.root.after(1000, self.tick)

    def refresh_link(self):
        if not self.server:
            return
        self.ip_lbl.configure(text=self.address())
        self.key_lbl.configure(text=self.server.key)
        self.url_lbl.configure(text=self.server.url)

    def address(self):
        return pd.lan_ip() + ("" if self.server.port == pd.DEFAULT_PORT else f":{self.server.port}")

    # -- server lifecycle
    def boot(self):
        missing = [] if getattr(sys, "frozen", False) else pd.missing_packages(self.test_var.get())
        if missing:
            if messagebox.askyesno(APP_NAME, f"Phone Deck needs {', '.join(missing)} (one-time install, "
                                             "needs internet).\n\nInstall now?"):
                self.install(missing)
            else:
                self.set_status("Missing " + ", ".join(missing), BAD)
            return
        self.start()
        self.check_updates()

    # -- updates
    def check_updates(self, manual=False):
        if manual:
            if self.checking:
                return
            # "Checking..." only if the answer takes over 300ms, then held at least 500ms
            self.checking, self.checking_shown = True, None
            self.upd_btn.set_enabled(False)
            self.root.after(300, self._show_checking)

        def work():
            updater.cleanup_installers()
            skip = None if manual else self.settings.get("skip_version")
            try:
                rel = updater.check(skip_version=skip, raise_errors=manual)
            except Exception as e:
                self.events.put(("checkfail", str(e)))
                return
            if rel:
                self.events.put(("update", rel))
            elif manual:
                self.events.put(("uptodate", None))
        threading.Thread(target=work, daemon=True).start()

    def _show_checking(self):
        if self.checking:
            self.checking_shown = time.time()
            self.upd_btn.set_text("Checking...")

    def end_check(self, answer=None):
        """Finish a manual check: show the answer on the button itself for 2s."""
        if not self.checking:
            return
        wait = 0 if self.checking_shown is None else max(0, int(500 - (time.time() - self.checking_shown) * 1000))

        def finish():
            self.checking = False
            self.upd_btn.set_enabled(True)
            if answer:
                self.upd_btn.set_text(answer)
                self.root.after(2000, lambda: self.checking or self.upd_btn.set_text("Check for updates"))
            else:
                self.upd_btn.set_text("Check for updates")
        self.root.after(wait, finish)

    def offer_update(self, rel):
        """The update popup: Update now / Later / Skip this version."""
        win = tk.Toplevel(self.root)
        win.title("Update available")
        win.configure(bg=BG)
        win.resizable(False, False)
        if os.path.exists(ICON_FILE):
            try:
                win.iconbitmap(ICON_FILE)
            except tk.TclError:
                pass
        win.attributes("-topmost", True)
        win.attributes("-alpha", 0.0 if MOTION else 1.0)
        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True, padx=px(22), pady=px(20))
        self.eyebrow(body, "Update available").pack(anchor="w")
        self.label(body, f"Phone Deck v{rel['version']} is out", 15, bold=True).pack(anchor="w", pady=(px(2), 0))
        self.label(body, f"You have v{pd.VERSION}. Your buttons, key and settings stay as they are.", 9,
                   SUB).pack(anchor="w", pady=(px(2), px(12)))
        notes = clean_notes(rel["notes"])
        if notes:
            box = Card(body, fill=CARD, pad=14, radius=12, fit_width=True)
            box.pack(fill="x", pady=(0, px(16)))
            self.label(box.inner, notes, 9, INK, wraplength=px(380), justify="left").pack(anchor="w")
        row = tk.Frame(body, bg=BG)
        row.pack(fill="x")

        fade = Tween(win, 0, lambda v: win.attributes("-alpha", v))

        def close():
            for b in buttons:  # inert while it fades out
                b.set_enabled(False)
            win.unbind("<Escape>")
            fade.to(0, DUR_POPUP_OUT, EASE_IN, done=win.destroy)

        def now():
            close()
            self.update_now(rel)

        def later():
            close()

        def skip():
            self.settings["skip_version"] = rel["version"]
            save_settings(self.settings)
            self.write(f"Skipped v{rel['version']}. 'Check for updates' still offers it.", "dim")
            close()

        buttons = [self.button(row, "Update now" if updater.can_self_update() else "Download", now, primary=True),
                   self.button(row, "Later", later),
                   self.button(row, "Skip this version", skip, kind="quiet")]
        buttons[0].pack(side="left")
        buttons[1].pack(side="left", padx=(px(8), 0))
        buttons[2].pack(side="right")
        win.protocol("WM_DELETE_WINDOW", later)
        win.bind("<Escape>", lambda e: later())
        win.bind("<Return>", lambda e: now())
        win.update_idletasks()
        x = self.root.winfo_rootx() + 30 if self.root.state() != "iconic" else 200
        y = self.root.winfo_rooty() + 80 if self.root.state() != "iconic" else 200
        win.geometry(f"+{x}+{y}")
        win.focus_force()
        fade.to(1, DUR_POPUP_IN, EASE_OUT)
        win.after(800, lambda: win.winfo_exists() and win.attributes("-topmost", False))

    def update_now(self, rel):
        if not updater.can_self_update():  # running from source: send them to the download page
            webbrowser.open(rel["url"])
            return
        new = updater.installer_path(rel)
        self.set_status(f"Downloading v{rel['version']}... 0%", ACCENT)
        self.write(f"Downloading Phone Deck v{rel['version']}...", "dim")

        def work():
            try:
                updater.download(rel, new, progress=lambda f: self.events.put(("upd_progress", (rel, f))))
                self.events.put(("upd_ready", (rel, new)))
            except Exception as e:
                try:
                    os.remove(new)
                except OSError:
                    pass
                self.events.put(("upd_failed", (rel, str(e))))
        threading.Thread(target=work, daemon=True).start()

    def finish_update(self, rel, new):
        self.write("Installing the update; Phone Deck restarts by itself...", "dim")
        self.stop()  # free the port for the new version
        try:
            updater.run_installer(new)
        except Exception as e:
            self.write(f"Update failed: {e}", "bad")
            if messagebox.askyesno(APP_NAME, f"Couldn't install the update ({e}).\n\n"
                                             "Open the download page to get it by hand?"):
                webbrowser.open(rel["url"])
            self.start()
            return
        self.root.after(300, self.root.destroy)  # after poll() has finished this round

    def install(self, pkgs):
        self.set_status("Installing " + ", ".join(pkgs) + "...", ACCENT)
        self.write("Installing " + " ".join(pkgs) + " ...", "dim")

        def work():
            r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *pkgs],
                               capture_output=True, text=True, creationflags=NO_WINDOW)
            self.events.put(("installed", (r.returncode, (r.stdout + r.stderr)[-600:])))
        threading.Thread(target=work, daemon=True).start()

    def start(self):
        try:
            self.server = pd.DeckServer(test=self.test_var.get(), on_event=lambda k, d: self.events.put((k, d)))
        except Exception as e:  # e.g. pynput failed to load
            self.set_status("Could not start", BAD)
            self.write(f"Could not start: {e}", "bad")
            return
        self.server.start()
        self.clients = 0
        self.started_at = time.time()
        self.toggle_btn.set_text("Stop server")
        self.refresh_link()
        self.refresh_status()

    def stop(self):
        if self.server:
            s, self.server = self.server, None
            s.stop()
        self.clients = 0
        self.started_at = None
        self.toggle_btn.set_text("Start server")
        self.refresh_status()

    def toggle(self):
        if self.server:
            self.stop()
            self.write("Stopped", "dim")
        else:
            self.start()

    def poll(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == "log":
                    self.write(data, "dim")
                elif kind == "clients":
                    self.clients = data
                    self.refresh_status()
                elif kind == "press":
                    self.presses += 1
                    self.metrics["presses"].configure(text=str(self.presses))
                    self.flash_press(data["label"], data["ok"])
                    if data["ok"]:
                        self.write(f"\u2713 {data['label']}", "ok")
                    else:
                        self.write(f"\u2717 {data['label']}: {data['error']}", "bad")
                elif kind == "stopped" and data:
                    self.server = None
                    self.started_at = None
                    self.toggle_btn.set_text("Start server")
                    self.set_status("Stopped", BAD)
                    self.write(data, "bad")
                elif kind == "update":
                    self.end_check()
                    self.offer_update(data)
                elif kind == "uptodate":
                    self.end_check("Up to date \u2713")
                    self.write(f"Phone Deck v{pd.VERSION} is the latest version.", "dim")
                elif kind == "checkfail":
                    self.end_check("Couldn't check")
                    self.write(f"Couldn't check for updates: {data}", "bad")
                elif kind == "upd_progress":
                    rel, f = data
                    self.set_status(f"Downloading v{rel['version']}... {int(f * 100)}%", ACCENT)
                elif kind == "upd_ready":
                    self.finish_update(*data)
                elif kind == "upd_failed":
                    rel, err = data
                    self.refresh_status()
                    self.write(f"Update download failed: {err}", "bad")
                    if messagebox.askyesno(APP_NAME, f"The update didn't download ({err}).\n\n"
                                                     "Open the download page instead?"):
                        webbrowser.open(rel["url"])
                elif kind == "installed":
                    code, out = data
                    if code == 0:
                        self.write("Installed.", "ok")
                        self.start()
                    else:
                        self.set_status("Install failed", BAD)
                        self.write(out, "bad")
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    # -- buttons
    def copy(self, text, what):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.write(f"{what} copied", "dim")
        return True

    def copy_link(self):
        return bool(self.server) and self.copy(self.server.url, "Link")

    def copy_ip(self):
        return bool(self.server) and self.copy(self.address(), "PC address")

    def copy_key(self):
        return bool(self.server) and self.copy(self.server.key, "Key")

    def edit_deck(self):
        """Open the button editor in the browser (this PC only). Without the server, fall back to Notepad."""
        if self.server:
            webbrowser.open(self.server.editor_url)
            self.write("Opened the button editor in your browser.", "dim")
            return
        pd.load_deck()  # make sure it exists
        try:
            if sys.platform == "win32":
                subprocess.Popen(["notepad.exe", pd.CONFIG])
            else:
                open_path(pd.CONFIG)
        except OSError:
            open_path(pd.CONFIG)
        self.write("The server is stopped, so deck.json opened in Notepad. Save it and the phone updates.", "dim")

    def new_key(self):
        if not self.server:
            return
        if messagebox.askyesno(APP_NAME, "Make a new key? Phones using the old link will need the new one.",
                               default=messagebox.NO):
            self.server.new_key()
            self.refresh_link()
            self.write("New key made. Enter it on the phone.", "dim")

    def toggle_test(self):
        self.settings["test"] = "1" if self.test_var.get() else "0"
        save_settings(self.settings)
        if self.server:
            self.stop()
            self.start()

    def refresh_startup_link(self):
        """If "Start with Windows" is on, point it at this copy of the app
        (it may have moved, e.g. from a downloaded exe to the installed one)."""
        if sys.platform == "win32" and os.path.exists(startup_link()):
            threading.Thread(target=lambda: self._quiet(make_shortcut, startup_link(), "--minimized"),
                             daemon=True).start()

    @staticmethod
    def _quiet(fn, *args):
        try:
            fn(*args)
        except Exception:
            pass

    def toggle_boot(self):
        try:
            if self.boot_var.get():
                make_shortcut(startup_link(), "--minimized")
                self.write("Phone Deck will start with Windows.", "dim")
            elif os.path.exists(startup_link()):
                os.remove(startup_link())
                self.write("Removed from Windows startup.", "dim")
        except Exception as e:
            self.boot_var.set(os.path.exists(startup_link()))
            self.boot_toggle.sync()
            messagebox.showerror(APP_NAME, f"Couldn't change startup: {e}")

    def add_claude_hooks(self):
        port = self.server.port if self.server else pd.DEFAULT_PORT
        if not messagebox.askyesno(APP_NAME, "Add two hooks to your Claude Code settings "
                                             "(~/.claude/settings.json)?\n\n"
                                             "Stop: buzz when Claude Code finishes.\n"
                                             "Notification: buzz when it needs your answer.\n\n"
                                             "Your other settings are kept, and a backup is saved as settings.json.bak."):
            return
        try:
            path, added = pd.install_claude_hooks(port)
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Couldn't update Claude Code settings: {e}\n\n"
                                           "Use \"Copy hook\" and paste it into the file yourself.")
            return
        if added:
            self.write(f"Added Claude Code hooks ({', '.join(added)}) to {path}", "ok")
            self.write("Restart Claude Code (or run /hooks) for them to take effect.", "dim")
        else:
            self.write("Claude Code already has the Phone Deck hooks.", "dim")

    def copy_hooks(self):
        port = self.server.port if self.server else pd.DEFAULT_PORT
        self.root.clipboard_clear()
        self.root.clipboard_append(json.dumps(pd.claude_hooks(port), indent=2))
        self.write("Hook settings copied. Paste them into ~/.claude/settings.json.", "dim")

    def test_buzz(self):
        if not self.server:
            self.write("Start the server first.", "bad")
            return
        if not self.clients:
            self.write("No phone is connected.", "bad")
            return
        self.server.notify("done", "Claude Code is done", "test from the PC")

    def desktop_shortcut(self):
        try:
            make_shortcut("desktop")
            self.write("Desktop shortcut created.", "ok")
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Couldn't create the shortcut: {e}")

    def quit(self):
        self.stop()
        self.root.destroy()


def dark_title_bar(root):
    """Windows 10/11: dark title bar to match the window (Windows 11 also takes its color)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        dwm = ctypes.windll.dwmapi
        on = ctypes.c_int(1)
        if dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), 4) != 0:  # DWMWA_USE_IMMERSIVE_DARK_MODE
            dwm.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(on), 4)  # older Windows 10 builds
        r, g, b = (int(BG[i:i + 2], 16) for i in (1, 3, 5))
        color = ctypes.c_int(r | (g << 8) | (b << 16))
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(color), 4)  # DWMWA_CAPTION_COLOR
    except Exception:
        pass


def main():
    global S, MOTION
    if sys.platform == "win32":
        try:  # crisp text on high-DPI screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    S = max(1.0, root.winfo_fpixels("1i") / 96)
    MOTION = motion_enabled()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
