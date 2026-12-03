"""DokiDub Setup. Styled to match the DokiDub launcher.

Portable: if a file called .portable sits next to this setup, DokiDub installs into that same folder
without asking. Otherwise you choose the install folder.
It builds DokiDub.exe into the install folder and can make Desktop / Start Menu shortcuts.
If Python is missing, a popup offers to install it (get_python.ps1).
"""
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox

APP = "DokiDub"
SETUP_VERSION = "1.1.4"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# The launcher runs the setup with --auto-update after a download: no clicks, reopen DokiDub, delete the setup.
AUTO = "--auto-update" in sys.argv
PY_CANDIDATES = [["py", "-3.13"], ["py", "-3.12"], ["py", "-3.14"], ["py"], ["python"]]
PAL = {
    "bg": "#FFF1F7", "panel": "#FFFFFF", "panel2": "#FFE4F1", "edge": "#F2C9DE",
    "text": "#4A2C5A", "ink": "#4A2C5A", "muted": "#8E7A9E", "accent": "#FF6FA5", "cyan": "#7DB8F5",
    "ok": "#3FBF7F", "warn": "#F5A623", "error": "#FF5C7A",
    "monika": "#6FD79A", "natsuki": "#FF7FAF", "sayori": "#7DB8F5", "yuri": "#B08CF5",
}


def here():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def payload_dir():
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, "payload")
    return here()


def is_portable():
    return os.path.isfile(os.path.join(here(), ".portable"))


def python_candidates():
    cands = [list(c) for c in PY_CANDIDATES]
    local = os.environ.get("LOCALAPPDATA", "")
    for v in ("313", "312", "314"):
        cands.append([os.path.join(local, "Programs", "Python", "Python" + v, "python.exe")])
    return cands


def find_python():
    for cand in python_candidates():
        try:
            if subprocess.run(cand + ["-m", "pip", "--version"], capture_output=True,
                              creationflags=NO_WINDOW).returncode == 0:
                return cand
        except OSError:
            pass
    return None


RECORD_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP)
RECORD_FILE = os.path.join(RECORD_DIR, "install.json")


def version_tuple(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return (0,)


def read_record():
    try:
        with open(RECORD_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def write_record(folder, shortcuts):
    os.makedirs(RECORD_DIR, exist_ok=True)
    with open(RECORD_FILE, "w", encoding="utf-8") as f:
        json.dump({"version": SETUP_VERSION, "install_dir": folder, "shortcuts": shortcuts}, f, indent=2)


def looks_like_dokidub(folder):
    return bool(folder) and os.path.isfile(os.path.join(folder, APP + ".exe"))


def is_drive_or_home(folder):
    p = os.path.abspath(folder)
    return os.path.dirname(p) == p or os.path.normcase(p) == os.path.normcase(os.path.expanduser("~"))


def wipe_folder(folder):
    """Delete everything in the folder. The running setup and the .portable marker are kept."""
    me = os.path.abspath(sys.executable) if getattr(sys, "frozen", False) else None
    for entry in os.listdir(folder):
        full = os.path.join(folder, entry)
        if (me and os.path.abspath(full) == me) or entry == ".portable":
            continue
        if os.path.isdir(full) and not os.path.islink(full):
            shutil.rmtree(full)
        else:
            os.remove(full)


def kill_running(say):
    """Close a running DokiDub (it may be sitting in the tray) so its exe can be replaced."""
    try:
        out = subprocess.run(["taskkill", "/IM", APP + ".exe", "/F"], capture_output=True, text=True,
                             creationflags=NO_WINDOW)
    except OSError:
        return
    if out.returncode == 0:
        say("Closed the running DokiDub so it can be replaced.")
        time.sleep(1.5)


def default_install_folder():
    if is_portable():
        return here()
    rec = read_record()
    if rec and looks_like_dokidub(rec.get("install_dir")):
        return rec["install_dir"]
    return os.path.join(os.path.expanduser("~"), "Documents", APP)


def q(text):
    return text.replace("'", "''")


class Setup(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("DokiDub Setup")
        self.geometry("720x640")
        self.resizable(False, False)
        self.configure(bg=PAL["bg"])
        self.portable = is_portable()
        self.events = queue.Queue()
        self.busy = False
        self.done_folder = None
        self.t = 0.0
        self.sweep_x = -180
        self.build_ui()
        self.after(100, self.poll)
        self.after(40, self.animate)
        if AUTO:
            self.withdraw()
            self.after(300, self.auto_start)

    def auto_start(self):
        rec = read_record()
        folder = rec["install_dir"] if rec and rec.get("install_dir") else default_install_folder()
        self.folder.set(folder)
        self.busy = True
        threading.Thread(target=self.install, args=(folder,), daemon=True).start()

    def auto_finish(self):
        exe = os.path.join(self.done_folder, APP + ".exe")
        try:
            subprocess.Popen([exe], cwd=self.done_folder)
        except OSError:
            pass
        if getattr(sys, "frozen", False):
            # This setup can't delete itself while running. Wait a moment, then delete it.
            subprocess.Popen(["cmd", "/c", 'ping -n 4 127.0.0.1 >nul & del /f /q "%s"' % sys.executable],
                             creationflags=NO_WINDOW)
        self.destroy()

    def build_ui(self):
        head = tk.Canvas(self, width=720, height=120, bg=PAL["panel"], highlightthickness=0, bd=0)
        head.pack(fill="x")
        self.head = head
        self.sweep = head.create_rectangle(-180, 0, -120, 120, fill=PAL["cyan"], outline="", stipple="gray12")
        head.create_text(28, 36, text="DOKIDUB", font=("Segoe UI Black", 26), fill=PAL["text"], anchor="w")
        head.create_text(30, 80, text="SETUP  //  %s" % ("PORTABLE" if self.portable else "INSTALLER"),
                         font=("Consolas", 9), fill=PAL["muted"], anchor="w")
        self.bar = head.create_rectangle(0, 116, 720, 120, fill=PAL["accent"], outline="")

        body = tk.Frame(self, bg=PAL["bg"])
        body.pack(fill="both", expand=True, padx=28, pady=18)

        tk.Label(body, text="INSTALL FOLDER", font=("Consolas", 9), fg=PAL["muted"], bg=PAL["bg"]).pack(anchor="w")
        row = tk.Frame(body, bg=PAL["bg"])
        row.pack(fill="x", pady=(6, 14))
        self.folder = tk.StringVar(value=default_install_folder())
        entry = tk.Entry(row, textvariable=self.folder, font=("Consolas", 10), bg=PAL["panel2"], fg=PAL["text"],
                         insertbackground=PAL["text"], relief="flat", bd=0, highlightthickness=1,
                         highlightbackground=PAL["edge"], highlightcolor=PAL["cyan"])
        entry.pack(side="left", fill="x", expand=True, ipady=7)
        if self.portable:
            entry.configure(state="readonly")
            tk.Label(body, text="Portable: DokiDub goes right where this setup is.", font=("Segoe UI", 9),
                     fg=PAL["muted"], bg=PAL["bg"]).pack(anchor="w", pady=(0, 12))
        else:
            self.neon_button(row, "browse", self.browse, PAL["cyan"]).pack(side="left", padx=(10, 0))

        self.desktop = tk.BooleanVar(value=True)
        self.startmenu = tk.BooleanVar(value=True)
        for text, var in (("make a Desktop shortcut", self.desktop),
                          ("make a Start Menu shortcut", self.startmenu)):
            tk.Checkbutton(body, text=text, variable=var, font=("Segoe UI", 10), fg=PAL["text"], bg=PAL["bg"],
                           activebackground=PAL["bg"], activeforeground=PAL["cyan"], selectcolor=PAL["panel2"],
                           bd=0, highlightthickness=0).pack(anchor="w", pady=2)

        self.install_btn = self.neon_button(body, "INSTALL DOKIDUB", self.start_install, PAL["accent"], solid=True)
        self.install_btn.pack(pady=18, ipadx=24, ipady=6)

        self.log = tk.Text(body, height=12, bg="#FFFFFF", fg="#2E8B57", relief="flat", bd=0,
                           font=("Consolas", 9), highlightthickness=1, highlightbackground=PAL["edge"],
                           wrap="word")
        self.log.pack(fill="both", expand=True)
        self.folder.trace_add("write", lambda *_: self.refresh_button())
        self.refresh_button()

    def existing_install(self):
        rec = read_record()
        return looks_like_dokidub(self.folder.get().strip()) or bool(
            rec and looks_like_dokidub(rec.get("install_dir")))

    def refresh_button(self):
        if hasattr(self, "install_btn") and not self.done_folder:
            self.install_btn.configure(text="UPDATE DOKIDUB" if self.existing_install() else "INSTALL DOKIDUB")

    def neon_button(self, parent, text, cmd, color, solid=False):
        base = color if solid else PAL["panel2"]
        fg = PAL["ink"] if solid else color
        btn = tk.Label(parent, text=text, font=("Segoe UI Semibold", 10), bg=base, fg=fg, cursor="hand2",
                       padx=14, pady=6, highlightthickness=1, highlightbackground=color)

        def on_enter(_):
            btn.configure(bg=PAL["edge"] if not solid else "#FF9CC0")

        def on_leave(_):
            btn.configure(bg=base)

        btn.bind("<Enter>", on_enter)
        btn.bind("<Leave>", on_leave)
        btn.bind("<Button-1>", lambda _: cmd() if not self.busy else None)
        return btn

    def browse(self):
        path = filedialog.askdirectory(title="Choose where DokiDub should go")
        if path:
            self.folder.set(os.path.join(path, APP) if os.path.basename(path).lower() != APP.lower() else path)

    def animate(self):
        self.t += 0.05
        w = self.head.winfo_width() or 720
        glow = (math.sin(self.t) + 1) / 2.0
        self.head.itemconfigure(self.bar, fill=PAL["accent"] if glow < 0.5 else PAL["cyan"])
        if self.busy:
            self.sweep_x = (self.sweep_x + 10) % (w + 180)
        else:
            self.sweep_x = -180
        self.head.coords(self.sweep, self.sweep_x - 180, 0, self.sweep_x - 120, 120)
        self.after(40, self.animate)

    def say(self, text):
        self.events.put(text)

    def poll(self):
        try:
            while True:
                item = self.events.get_nowait()
                if item == "__DONE__":
                    self.finish_ok()
                    continue
                if item == "__AUTO_DONE__":
                    self.auto_finish()
                    return
                if item == "__AUTO_FAILED__":
                    self.deiconify()
                    continue
                self.log.insert("end", item + "\n")
                self.log.see("end")
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def finish_ok(self):
        self.install_btn.configure(text="OPEN DOKIDUB")

    def open_dokidub(self):
        exe = os.path.join(self.done_folder, APP + ".exe")
        try:
            subprocess.Popen([exe], cwd=self.done_folder)
        except OSError as e:
            messagebox.showerror("Could not open", str(e))
            return
        self.destroy()

    def start_install(self):
        folder = self.folder.get().strip()
        if not folder:
            messagebox.showerror("No folder", "Choose an install folder first.")
            return
        if self.done_folder:
            self.open_dokidub()
            return
        if self.busy:
            return
        self.busy = True
        threading.Thread(target=self.install, args=(folder,), daemon=True).start()

    def install(self, folder):
        try:
            if find_python() is None:
                self.say("Python isn't installed. Asking to install it...")
                ps1 = os.path.join(payload_dir(), "get_python.ps1")
                subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1],
                               creationflags=NO_WINDOW)
                if find_python() is None:
                    raise RuntimeError("Python is still missing. Install Python 3.13 from python.org, then run setup again.")
                self.say("Python is ready.")
            kill_running(self.say)
            rec = read_record()
            upgrade = rec is None or version_tuple(rec.get("version")) < version_tuple(SETUP_VERSION)
            targets = []
            if rec and looks_like_dokidub(rec.get("install_dir")) and not is_drive_or_home(rec["install_dir"]):
                targets.append(rec["install_dir"])
            if looks_like_dokidub(folder) and not is_drive_or_home(folder) and folder not in targets:
                targets.append(folder)
            if upgrade and targets:
                old_ver = rec.get("version") if rec else "an older install (no version record)"
                for old in targets:
                    self.say("Upgrading %s to %s. Wiping the old folder: %s" % (old_ver, SETUP_VERSION, old))
                    if rec:
                        for lnk in rec.get("shortcuts", []):
                            if os.path.isfile(lnk):
                                os.remove(lnk)
                    try:
                        wipe_folder(old)
                    except OSError as e:
                        raise RuntimeError("Could not wipe the old folder. Close DokiDub and try again. (%s)" % e)
            os.makedirs(folder, exist_ok=True)
            self.say("Installing into: " + folder)
            self.copy_files(folder)
            if not self.build(folder):
                raise RuntimeError("the build failed, see the messages above")
            shortcuts = []
            if self.desktop.get() or self.startmenu.get():
                shortcuts = self.make_shortcuts(folder)
            write_record(folder, shortcuts)
            self.say("Recorded install: v%s" % SETUP_VERSION)
            self.say("")
            self.say("All done! DokiDub.exe is in: " + folder)
            self.say("Launch it with the DokiDub shortcut or DokiDub.exe.")
            self.done_folder = folder
            self.events.put("__AUTO_DONE__" if AUTO else "__DONE__")
        except Exception as e:
            self.say("ERROR: " + str(e))
            if AUTO:
                self.events.put("__AUTO_FAILED__")
            self.after(0, lambda: messagebox.showerror("Setup failed", str(e)))
        finally:
            self.busy = False

    def copy_files(self, folder):
        src = payload_dir()
        for name in ("DokiDub.py", "DokiDub.ico"):
            dest = os.path.join(folder, name)
            if os.path.abspath(os.path.join(src, name)) != os.path.abspath(dest):
                shutil.copy2(os.path.join(src, name), dest)
                self.say("copied " + name)
        mod_dest = os.path.join(folder, "mod")
        os.makedirs(mod_dest, exist_ok=True)
        mod_src = os.path.join(src, "mod", "zz_fishvoice_core.rpy")
        if os.path.abspath(mod_src) != os.path.abspath(os.path.join(mod_dest, "zz_fishvoice_core.rpy")):
            shutil.copy2(mod_src, mod_dest)
        self.say("copied the mod")

    def run_logged(self, cmd, cwd):
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
        for line in proc.stdout:
            line = line.rstrip()
            if line:
                self.say("  " + line[:160])
        return proc.wait()

    def build(self, folder):
        for candidate in python_candidates():
            try:
                ok = subprocess.run(candidate + ["--version"], capture_output=True,
                                    creationflags=NO_WINDOW).returncode == 0
            except OSError:
                ok = False
            if not ok:
                continue
            self.say("Building with: " + " ".join(candidate))
            if self.run_logged(candidate + ["-m", "pip", "install", "--upgrade", "pillow", "pystray",
                                            "pyinstaller"], folder) != 0:
                self.say("pip failed with this Python, trying the next one...")
                continue
            build_dir = os.path.join(folder, "_build")
            code = self.run_logged(candidate + ["-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
                                                "--name", APP, "--icon", os.path.join(folder, "DokiDub.ico"),
                                                "--distpath", folder, "--workpath", build_dir,
                                                "--specpath", build_dir,
                                                "--add-data", os.path.join(folder, "mod") + ";mod",
                                                "--add-data", os.path.join(folder, "DokiDub.ico") + ";.",
                                                os.path.join(folder, "DokiDub.py")], folder)
            shutil.rmtree(build_dir, ignore_errors=True)
            if code == 0 and os.path.isfile(os.path.join(folder, APP + ".exe")):
                self.say("Built DokiDub.exe")
                return True
            self.say("PyInstaller failed with this Python, trying the next one...")
        return False

    def desktop_folder(self):
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "[Environment]::GetFolderPath('Desktop')"],
                             capture_output=True, text=True, creationflags=NO_WINDOW)
        path = out.stdout.strip()
        return path or os.path.join(os.path.expanduser("~"), "Desktop")

    def make_shortcuts(self, folder):
        exe = os.path.join(folder, APP + ".exe")
        places = []
        if self.desktop.get():
            places.append(self.desktop_folder())
        if self.startmenu.get():
            places.append(os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                                       r"Microsoft\Windows\Start Menu\Programs"))
        made = []
        for place in places:
            os.makedirs(place, exist_ok=True)
            lnk = os.path.join(place, "DokiDub.lnk")
            ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
                  "$s.TargetPath='%s';$s.WorkingDirectory='%s';$s.IconLocation='%s';$s.Save()") % (
                q(lnk), q(exe), q(folder), q(exe))
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                           check=True, creationflags=NO_WINDOW)
            made.append(lnk)
            self.say("shortcut made: " + lnk)
        return made


if __name__ == "__main__":
    Setup().mainloop()
