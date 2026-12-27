"""Install into the game's folder, and take everything out again.

Installing only adds: winhttp.dll beside PES2019.exe (Windows loads it with the game) and
a folder pes19-online. No file of the game is opened for writing, so uninstalling, which
removes just those, leaves the game exactly as it was.
"""
import logging
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time

from . import windows
from .edits import ASIDE, Edits
from .helper import open_friends

log = logging.getLogger("pes19")
FOLDER, PROGRAM, ADDON = "pes19-online", "PES19-Online.exe", "winhttp.dll"
OURS = b"PES19-Online-%lu"         # only our add-on has this inside
GAME_VERSION = 0x5BAD5408          # 1.02.00, see addon/menu.h
OUR_DATA = ("friends.json", "friends.json.new", "helper.log", "helper.log.1", "addon.log", "edits.log",
            "launcher.log", "launcher.url", "settings.json", "stock.json")       # the last four: from the first test version


class Problem(Exception):
    """Something the person has to know. Nothing was changed."""


def bundled(name):
    """A file that travels inside the setup program."""
    folder = getattr(sys, "_MEIPASS", None) or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "addon", "build")
    return os.path.join(folder, name)


def is_ours(path):
    with open(path, "rb") as f:
        return OURS in f.read()


def game_version(path):
    with open(path, "rb") as f:
        head = f.read(0x1000)
    try:
        at = struct.unpack_from("<I", head, 0x3C)[0]
        return struct.unpack_from("<I", head, at + 8)[0] if head[at:at + 4] == b"PE\0\0" else 0
    except struct.error:
        return 0


def installed(game):
    addon = os.path.join(os.path.dirname(game), ADDON)
    return os.path.exists(addon) and is_ours(addon)


def _check(game):
    if not windows.valid_game(game):
        raise Problem(f"Choose {windows.GAME_EXE} in your game folder.")
    if windows.game_running():
        raise Problem("PES 2019 is running. Close it first.")
    addon = os.path.join(os.path.dirname(game), ADDON)
    if os.path.exists(addon) and not is_ours(addon):
        raise Problem("Another mod already uses winhttp.dll in the game folder. Remove that one first.")


def _place(source, target):
    """All or nothing: a copy beside it first, then a rename."""
    shutil.copyfile(source, target + ".new")
    for attempt in range(40):                 # a helper from the last game may need a moment to end
        try:
            os.replace(target + ".new", target)
            return
        except PermissionError:
            if attempt == 39:
                os.remove(target + ".new")
                raise
            time.sleep(0.25)


def install(game, name, program=None):
    _check(game)
    if game_version(game) != GAME_VERSION:
        raise Problem("This is another version of PES 2019. The mod is made for version 1.02.00 (Data Pack 2.00), "
                      "and all friends need the same one.")
    home = os.path.join(os.path.dirname(game), FOLDER)
    data = os.path.join(home, "data")
    os.makedirs(data, exist_ok=True)
    program = program or sys.executable
    _place(program, os.path.join(home, PROGRAM))
    friends = open_friends(data, name)
    if name.strip() and friends.name != name:
        friends.rename(name)
    _place(bundled(ADDON), os.path.join(os.path.dirname(game), ADDON))        # last: it switches the mod on


def _remove(path):
    for attempt in range(60):
        try:
            os.remove(path)
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if attempt == 59:
                raise
            time.sleep(0.25)


def uninstall(game):
    """Returns where safety copies of edited players remain, or ""."""
    _check(game)
    home = os.path.join(os.path.dirname(game), FOLDER)
    edits = Edits(os.path.join(home, PROGRAM))
    if edits.disconnect():
        raise Problem("Your edited players are still put aside. Try again in a moment.")
    _remove(os.path.join(os.path.dirname(game), ADDON))
    for name in OUR_DATA:
        _remove(os.path.join(home, "data", name))
    _remove(os.path.join(home, PROGRAM))
    for folder in (os.path.join(home, "data"), home):
        try:
            os.rmdir(folder)                  # stays if somebody put something of their own in it
        except OSError:
            pass
    shutil.rmtree(os.path.join(os.environ.get("LOCALAPPDATA", home), "PES19 Online"), ignore_errors=True)
    return next((os.path.join(edits.root, d, ASIDE) for d in _folders(edits.root)
                 if os.path.isdir(os.path.join(edits.root, d, ASIDE))), "")


def _folders(root):
    return os.listdir(root) if os.path.isdir(root) else []


def known_name(game):
    """The name chosen at an earlier install."""
    path = os.path.join(os.path.dirname(game), FOLDER, "data", "friends.json")
    try:
        return open_friends(os.path.dirname(path)).name if os.path.exists(path) else ""
    except (OSError, ValueError, KeyError):
        return ""


# --- the window ------------------------------------------------------------

BLUE, DARK, WHITE = "#0d76ec", "#1b1440", "#ffffff"
HOW = ("Start PES 2019 as you always do and open the Online page:\n"
       "•  Create Match Room: copies your friend code. Send it to your friend.\n"
       "•  Join: copy your friend's code first, then press it.")


def window(game=""):
    import tkinter as tk
    from tkinter import filedialog

    game = game or windows.find_game(os.path.dirname(sys.executable)) or windows.find_game(os.getcwd())
    root = tk.Tk()
    root.title("PES 2019 Online")
    root.configure(bg=DARK, padx=28, pady=24)
    root.resizable(False, False)
    path, name, text = tk.StringVar(value=game), tk.StringVar(value=known_name(game) if game else ""), tk.StringVar()

    def label(content, size=10, bold=False, **more):
        return tk.Label(root, text=content, bg=DARK, fg=WHITE, anchor="w", justify="left",
                        font=("Segoe UI", size, "bold" if bold else "normal"), **more)

    label("PES 2019 Online", 20, True).grid(row=0, column=0, columnspan=2, sticky="w")
    label("Play your friends over the internet. No Steam, no IP addresses.").grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 16))
    label("Your name (friends see it)").grid(row=2, column=0, sticky="w")
    tk.Entry(root, textvariable=name, font=("Segoe UI", 12), width=52).grid(row=3, column=0, columnspan=2, sticky="we", pady=(2, 12), ipady=4)
    label(f"Where is {windows.GAME_EXE}?").grid(row=4, column=0, sticky="w")
    tk.Entry(root, textvariable=path, font=("Segoe UI", 10), width=52).grid(row=5, column=0, sticky="we", pady=(2, 16), ipady=5)

    def browse():
        chosen = filedialog.askopenfilename(title=f"Where is {windows.GAME_EXE}?", filetypes=[(windows.GAME_EXE, windows.GAME_EXE)])
        if chosen:
            path.set(os.path.normpath(chosen))
            name.set(name.get() or known_name(path.get()))
            refresh()

    def button(content, command, color):
        return tk.Button(root, text=content, command=command, bg=color, fg=WHITE, activebackground=color, activeforeground=WHITE,
                         disabledforeground="#8f8bb0", relief="flat", bd=0, font=("Segoe UI", 12, "bold"), padx=18, pady=8, cursor="hand2")

    button("Browse", browse, "#3a3170").grid(row=5, column=1, sticky="e", padx=(8, 0), pady=(2, 16))
    label("", textvariable=text, wraplength=500, height=6).grid(row=7, column=0, columnspan=2, sticky="nw", pady=(16, 0))

    def attempt(work, done):
        text.set("One moment...")
        root.update()
        try:
            extra = work()
            text.set(done + (f"\nSafety copies of your edited players are still in:\n{extra}" if extra else ""))
        except Problem as problem:
            text.set(str(problem))
        except PermissionError:
            text.set("Windows does not let me write in that folder. Close this window, right-click the setup "
                     "program and choose \"Run as administrator\".")
        except OSError as error:
            text.set(f"That did not work: {error}")
        refresh(keep=True)

    def do_install():
        if not name.get().strip():
            text.set("Type your name first.")
            return
        attempt(lambda: install(path.get(), name.get()), "Installed.\n" + HOW)

    install_button = button("Install", do_install, BLUE)
    install_button.grid(row=6, column=0, sticky="w")
    remove_button = button("Uninstall", lambda: attempt(lambda: uninstall(path.get()), "Removed. Your game is as it was before."), "#7a2347")
    remove_button.grid(row=6, column=1, sticky="e")

    def refresh(keep=False):
        there = windows.valid_game(path.get()) and installed(path.get())
        remove_button.configure(state="normal" if there else "disabled")
        install_button.configure(text="Install again / update" if there else "Install")
        if not keep:
            text.set("Installed.\n" + HOW if there else "This adds two things to the game folder and changes none of the game's files.")

    refresh()
    root.mainloop()


def start():
    """The setup window. The installed program can't remove itself, so it opens a copy of itself."""
    here = os.path.dirname(sys.executable)
    if windows.FROZEN and os.path.basename(here).lower() == FOLDER:
        copy = os.path.join(tempfile.mkdtemp(prefix="pes19-setup-"), "PES19-Online-Setup.exe")
        shutil.copyfile(sys.executable, copy)
        subprocess.Popen([copy, "--setup", os.path.join(os.path.dirname(here), windows.GAME_EXE)], env=windows._clean_start())
        return
    window(sys.argv[2] if sys.argv[1:2] == ["--setup"] and len(sys.argv) == 3 else "")
