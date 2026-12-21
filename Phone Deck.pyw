"""
Phone Deck: the window app. Double-click this file (or PhoneDeck.exe) to start
the deck server with no terminal. It shows the link for the phone, the buttons
pressed, and settings like "Start with Windows".
"""
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phone_deck as pd  # noqa: E402
import updater  # noqa: E402

WEBSITE = "sohan.website/deck"
APP_NAME = "Phone Deck"
ICON_FILE = os.path.join(pd.BUNDLE, "icon.ico")
SETTINGS = os.path.join(pd.DATA, "settings.txt")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

BG, CARD, EDGE = "#0f1216", "#171c22", "#262d36"
INK, SUB, ACCENT, GOOD, BAD = "#f0f3f5", "#8d99a8", "#3d8bfd", "#30c46c", "#e5484d"
FONT = "Segoe UI" if sys.platform == "win32" else "Helvetica"
MONO = "Consolas" if sys.platform == "win32" else "Courier"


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


# ---------------------------------------------------------------- window
class App:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.server = None
        self.settings = load_settings()
        self.clients = 0

        root.title(APP_NAME)
        root.configure(bg=BG)
        root.geometry("460x760")
        root.minsize(420, 640)
        if os.path.exists(ICON_FILE):
            try:
                root.iconbitmap(ICON_FILE)
            except tk.TclError:
                pass
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self.build()
        root.after(100, self.poll)
        root.after(50, self.boot)
        root.after(1500, self.refresh_startup_link)
        if "--minimized" in sys.argv:
            root.iconify()

    # -- ui helpers
    def label(self, parent, text="", size=10, color=INK, bold=False, font=None, **kw):
        return tk.Label(parent, text=text, bg=parent["bg"], fg=color,
                        font=(font or FONT, size, "bold" if bold else "normal"), **kw)

    def button(self, parent, text, cmd, primary=False):
        b = tk.Button(parent, text=text, command=cmd, relief="flat", bd=0, cursor="hand2",
                      bg=ACCENT if primary else EDGE, fg="#ffffff", activebackground="#5aa2ff" if primary else "#333c47",
                      activeforeground="#ffffff", font=(FONT, 10, "bold"), padx=12, pady=7)
        return b

    def check(self, parent, text, var, cmd):
        return tk.Checkbutton(parent, text=text, variable=var, command=cmd, bg=parent["bg"], fg=INK,
                              selectcolor=CARD, activebackground=parent["bg"], activeforeground=INK,
                              font=(FONT, 10), anchor="w", bd=0, highlightthickness=0)

    def card(self, parent):
        f = tk.Frame(parent, bg=CARD, highlightbackground=EDGE, highlightthickness=1)
        f.pack(fill="x", padx=16, pady=(0, 12))
        return f

    def build(self):
        r = self.root
        head = tk.Frame(r, bg=BG)
        head.pack(fill="x", padx=16, pady=(16, 12))
        title = tk.Frame(head, bg=BG)
        title.pack(fill="x")
        self.label(title, "Phone Deck", 20, bold=True).pack(side="left")
        self.label(title, f"v{pd.VERSION}", 9, SUB).pack(side="left", padx=(8, 0), pady=(10, 0))
        self.upd_link = tk.Label(title, text="Check for updates", bg=BG, fg=ACCENT, cursor="hand2",
                                 font=(FONT, 9, "underline"))
        self.upd_link.pack(side="right", pady=(10, 0))
        self.upd_link.bind("<Button-1>", lambda e: self.check_updates(manual=True))
        st = tk.Frame(head, bg=BG)
        st.pack(anchor="w", pady=(4, 0))
        self.dot = tk.Canvas(st, width=12, height=12, bg=BG, highlightthickness=0)
        self.dot_id = self.dot.create_oval(2, 2, 11, 11, fill=SUB, outline="")
        self.dot.pack(side="left", padx=(0, 6))
        self.status = self.label(st, "Starting...", 10, SUB)
        self.status.pack(side="left")

        # phone instructions
        c = self.card(r)
        inner = tk.Frame(c, bg=CARD)
        inner.pack(fill="x", padx=14, pady=12)
        self.label(inner, "ON THE PHONE", 8, SUB, bold=True).pack(anchor="w")
        self.label(inner, f"Open {WEBSITE} and enter:", 10).pack(anchor="w", pady=(6, 4))
        grid = tk.Frame(inner, bg=CARD)
        grid.pack(anchor="w")
        self.label(grid, "PC address", 9, SUB).grid(row=0, column=0, sticky="w", padx=(0, 18))
        self.label(grid, "Key", 9, SUB).grid(row=0, column=1, sticky="w")
        self.ip_lbl = self.label(grid, "...", 15, bold=True, font=MONO)
        self.ip_lbl.grid(row=1, column=0, sticky="w", padx=(0, 18))
        self.key_lbl = self.label(grid, "...", 15, ACCENT, bold=True, font=MONO)
        self.key_lbl.grid(row=1, column=1, sticky="w")
        self.label(inner, "or type the full link:", 9, SUB).pack(anchor="w", pady=(10, 2))
        row = tk.Frame(inner, bg=CARD)
        row.pack(fill="x")
        self.url_lbl = self.label(row, "...", 9, INK, font=MONO, anchor="w")
        self.url_lbl.pack(side="left", fill="x", expand=True)
        self.button(row, "Copy", self.copy_link).pack(side="right")

        # actions
        bar = tk.Frame(r, bg=BG)
        bar.pack(fill="x", padx=16, pady=(0, 12))
        self.button(bar, "Edit buttons", self.edit_deck, primary=True).pack(side="left")
        self.button(bar, "Open folder", lambda: open_path(pd.DATA)).pack(side="left", padx=6)
        self.button(bar, "New key", self.new_key).pack(side="left")
        self.toggle_btn = self.button(bar, "Stop", self.toggle)
        self.toggle_btn.pack(side="right")

        # settings
        c2 = self.card(r)
        inner2 = tk.Frame(c2, bg=CARD)
        inner2.pack(fill="x", padx=10, pady=8)
        self.test_var = tk.BooleanVar(value=self.settings.get("test") == "1")
        self.check(inner2, "Test mode (log presses, don't press keys)", self.test_var, self.toggle_test).pack(fill="x")
        if sys.platform == "win32":
            self.boot_var = tk.BooleanVar(value=os.path.exists(startup_link()))
            self.check(inner2, "Start when Windows starts (minimized)", self.boot_var, self.toggle_boot).pack(fill="x")
            link = tk.Label(inner2, text="Create desktop shortcut", bg=CARD, fg=ACCENT, cursor="hand2",
                            font=(FONT, 10, "underline"))
            link.pack(anchor="w", padx=4, pady=(4, 2))
            link.bind("<Button-1>", lambda e: self.desktop_shortcut())

        # Claude Code
        c3 = self.card(r)
        inner3 = tk.Frame(c3, bg=CARD)
        inner3.pack(fill="x", padx=14, pady=10)
        self.label(inner3, "CLAUDE CODE", 8, SUB, bold=True).pack(anchor="w")
        self.label(inner3, "Buzz the phone when Claude Code finishes or needs you.", 10,
                   wraplength=400, justify="left").pack(anchor="w", pady=(4, 8))
        row3 = tk.Frame(inner3, bg=CARD)
        row3.pack(fill="x")
        self.button(row3, "Add to Claude Code", self.add_claude_hooks, primary=True).pack(side="left")
        self.button(row3, "Copy hook", self.copy_hooks).pack(side="left", padx=6)
        self.button(row3, "Test buzz", self.test_buzz).pack(side="left")

        # activity
        self.label(r, "ACTIVITY", 8, SUB, bold=True).pack(anchor="w", padx=18)
        logf = tk.Frame(r, bg=CARD, highlightbackground=EDGE, highlightthickness=1)
        logf.pack(fill="both", expand=True, padx=16, pady=(4, 8))
        self.log = tk.Text(logf, bg=CARD, fg=INK, bd=0, highlightthickness=0, font=(MONO, 9), wrap="word",
                           padx=10, pady=8, state="disabled", height=8)
        self.log.pack(fill="both", expand=True)
        self.log.tag_config("ok", foreground=GOOD)
        self.log.tag_config("bad", foreground=BAD)
        self.log.tag_config("dim", foreground=SUB)
        self.label(r, "Phone can't connect? Same Wi-Fi, and allow Phone Deck / Python through "
                      "Windows Firewall on Private networks.", 8, SUB, wraplength=420, justify="left"
                   ).pack(anchor="w", padx=18, pady=(0, 12))

    # -- logging
    def write(self, text, tag=None):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", tag)
        lines = int(self.log.index("end-1c").split(".")[0])
        if lines > 300:
            self.log.delete("1.0", f"{lines - 300}.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def set_status(self, text, color):
        self.status.configure(text=text)
        self.dot.itemconfigure(self.dot_id, fill=color)

    def refresh_status(self):
        if not self.server:
            self.set_status("Stopped", SUB)
            return
        n = self.clients
        phones = "no phones connected" if n == 0 else f"{n} phone{'s' if n != 1 else ''} connected"
        mode = " (test mode)" if self.server.test else ""
        self.set_status(f"Running{mode} \u00b7 {phones}", GOOD if n else ACCENT)

    def refresh_link(self):
        if not self.server:
            return
        self.ip_lbl.configure(text=pd.lan_ip() + ("" if self.server.port == pd.DEFAULT_PORT else f":{self.server.port}"))
        self.key_lbl.configure(text=self.server.key)
        self.url_lbl.configure(text=self.server.url)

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
        def work():
            updater.cleanup_installers()
            skip = None if manual else self.settings.get("skip_version")
            rel = updater.check(skip_version=skip)
            if rel:
                self.events.put(("update", rel))
            elif manual:
                self.events.put(("uptodate", None))
        threading.Thread(target=work, daemon=True).start()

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
        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True, padx=20, pady=18)
        self.label(body, f"Phone Deck v{rel['version']} is out", 15, bold=True).pack(anchor="w")
        self.label(body, f"You have v{pd.VERSION}.", 10, SUB).pack(anchor="w", pady=(2, 10))
        notes = rel["notes"]
        if notes:
            if len(notes) > 700:
                notes = notes[:700].rsplit("\n", 1)[0] + "\n..."
            self.label(body, notes.replace("**", ""), 9, INK, wraplength=380, justify="left").pack(anchor="w", pady=(0, 12))
        row = tk.Frame(body, bg=BG)
        row.pack(fill="x")

        def now():
            win.destroy()
            self.update_now(rel)

        def later():
            win.destroy()

        def skip():
            self.settings["skip_version"] = rel["version"]
            save_settings(self.settings)
            self.write(f"Skipped v{rel['version']}. 'Check for updates' still offers it.", "dim")
            win.destroy()

        self.button(row, "Update now" if updater.can_self_update() else "Download", now, primary=True).pack(side="left")
        self.button(row, "Later", later).pack(side="left", padx=6)
        self.button(row, "Skip this version", skip).pack(side="left")
        win.protocol("WM_DELETE_WINDOW", later)
        win.update_idletasks()
        x = self.root.winfo_rootx() + 30 if self.root.state() != "iconic" else 200
        y = self.root.winfo_rooty() + 80 if self.root.state() != "iconic" else 200
        win.geometry(f"+{x}+{y}")
        win.after(800, lambda: win.attributes("-topmost", False))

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
        self.toggle_btn.configure(text="Stop")
        self.refresh_link()
        self.refresh_status()

    def stop(self):
        if self.server:
            s, self.server = self.server, None
            s.stop()
        self.clients = 0
        self.toggle_btn.configure(text="Start")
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
                    if data["ok"]:
                        self.write(f"\u2713 {data['label']}", "ok")
                    else:
                        self.write(f"\u2717 {data['label']}: {data['error']}", "bad")
                elif kind == "stopped" and data:
                    self.server = None
                    self.toggle_btn.configure(text="Start")
                    self.set_status("Stopped", BAD)
                    self.write(data, "bad")
                elif kind == "update":
                    self.offer_update(data)
                elif kind == "uptodate":
                    self.write(f"Phone Deck v{pd.VERSION} is the latest version.", "dim")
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
    def copy_link(self):
        if self.server:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.server.url)
            self.write("Link copied", "dim")

    def edit_deck(self):
        pd.load_deck()  # make sure it exists
        try:
            if sys.platform == "win32":
                subprocess.Popen(["notepad.exe", pd.CONFIG])
            else:
                open_path(pd.CONFIG)
        except OSError:
            open_path(pd.CONFIG)
        self.write("Save deck.json and the phone updates by itself.", "dim")

    def new_key(self):
        if not self.server:
            return
        if messagebox.askyesno(APP_NAME, "Make a new key? Phones using the old link will need the new one."):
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


def main():
    if sys.platform == "win32":
        try:  # crisp text on high-DPI screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
