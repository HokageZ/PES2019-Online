"""Install into the game's folder, and take everything out again.

Installing only adds: winhttp.dll beside PES2019.exe (Windows loads it with the game) and
a folder pes19-online. No file of the game is opened for writing, so uninstalling, which
removes just those, leaves the game exactly as it was.
"""
import contextlib
import functools
import glob
import json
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
from .friends import friends_file, open_friends

log = logging.getLogger("pes19")
FOLDER, PROGRAM, ADDON = "pes19-online", "PES19-Online.exe", "winhttp.dll"
AT_WORK = "PES19-Online-setup"     # this name exists while files are put in place or removed: helpers make room
OFFLINE = "offline"                # in the data folder: while this file exists, the game starts without the online part
UPDATES = "update"                 # in the data folder: a version that waits for the game to close
LINE = "line.json"                 # in the data folder: how good the line was in the last online match
OURS = b"PES19-Online-%lu"         # only our add-on has this inside
GAME_VERSION = 0x5BAD5408          # 1.02.00, see addon/menu.h
OUR_DATA = ("friends.json", "friends.json.new", "helper.log", "helper.log.1", "addon.log", "edits.log", "update.log", OFFLINE, LINE, LINE + ".new",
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


def _swap(target):
    for attempt in range(60):                 # a helper from the last game may need a moment to end
        if windows.game_running():
            raise Problem("PES 2019 is running. Close it first.")
        try:
            return os.replace(target + ".new", target)
        except PermissionError:
            if attempt == 59:
                raise
            time.sleep(0.25)


def _place(program, addon):
    """Both or none, each a (source, target): two that don't belong together would play different matches.
    The slow copies come first, then two renames."""
    old = program[1] + ".old"
    try:
        for source, target in (program, addon):
            shutil.copyfile(source, target + ".new")
        if os.path.exists(program[1]):
            shutil.copy2(program[1], old)
        _swap(program[1])
        try:
            _swap(addon[1])                   # last: it switches the mod on
        except (OSError, Problem):
            if os.path.exists(old):
                os.replace(old, program[1])
            else:
                os.remove(program[1])
            raise
    finally:
        for left in (program[1] + ".new", addon[1] + ".new", old):
            with contextlib.suppress(OSError):
                os.remove(left)


def _alone(job):
    @functools.wraps(job)
    def run(*args, **more):
        signal = windows.Signal(AT_WORK)
        try:
            return job(*args, **more)
        finally:
            signal.close()
    return run


@_alone
def install(game, name, program=None):
    _check(game)
    if game_version(game) != GAME_VERSION:
        raise Problem("This is another version of PES 2019. The mod is made for version 1.02.00 (Data Pack 2.00), "
                      "and all friends need the same one.")
    home = os.path.join(os.path.dirname(game), FOLDER)
    data = os.path.join(home, "data")
    os.makedirs(data, exist_ok=True)
    friends = open_friends(friends_file(data), name)
    if name.strip() and friends.name != name:
        friends.rename(name)
    _place((program or sys.executable, os.path.join(home, PROGRAM)), (bundled(ADDON), os.path.join(os.path.dirname(game), ADDON)))
    _remove(os.path.join(data, "friends.json"))                               # version 0.1 had it there


def update(game, program=None):
    """Put this version in the place of an older one. False if there is none."""
    program = program or sys.executable
    if not installed(game) or not installed_version(game) < windows.file_version(program):
        return False
    install(game, "", program)                # keeps the name
    return True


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


@_alone
def uninstall(game, keep_friends=True):
    """Returns where safety copies of edited players remain, or ""."""
    _check(game)
    home = os.path.join(os.path.dirname(game), FOLDER)
    friends = friends_file(os.path.join(home, "data"))                        # brought over from version 0.1 if need be
    edits = Edits(os.path.join(home, PROGRAM))
    if edits.disconnect():
        raise Problem("Your edited players are still put aside. Try again in a moment.")
    _remove(os.path.join(os.path.dirname(game), ADDON))
    for name in OUR_DATA:
        _remove(os.path.join(home, "data", name))
    _remove(os.path.join(home, PROGRAM))
    shutil.rmtree(os.path.join(home, "data", UPDATES), ignore_errors=True)
    for folder in (os.path.join(home, "data"), home):
        try:
            os.rmdir(folder)                  # stays if somebody put something of their own in it
        except OSError:
            pass
    shutil.rmtree(os.path.join(os.environ.get("LOCALAPPDATA", home), "PES19 Online"), ignore_errors=True)
    if not keep_friends:
        _remove(friends)
        with contextlib.suppress(OSError):
            os.rmdir(os.path.dirname(friends))
    return next((os.path.join(edits.root, d, ASIDE) for d in _folders(edits.root)
                 if os.path.isdir(os.path.join(edits.root, d, ASIDE))), "")


def _folders(root):
    return os.listdir(root) if os.path.isdir(root) else []


def friends_of(game):
    return open_friends(friends_file(os.path.join(os.path.dirname(game), FOLDER, "data")))


def offline(game):
    """Does the game start without the online part? The add-on looks for the same file (addon.cpp)."""
    return os.path.exists(os.path.join(os.path.dirname(game), FOLDER, "data", OFFLINE))


def last_line(game):
    """What the helper wrote about the last online match (steady.Quality), or None."""
    try:
        with open(os.path.join(os.path.dirname(game), FOLDER, "data", LINE), encoding="utf-8") as f:
            told = json.load(f)
        return {"direct": told["direct"] is True, "delay": int(told["delay"]), "lost": float(told["lost"]),
                "left": 100 * int(told["missing"]) / max(1, int(told["packets"]) + int(told["missing"]))}
    except (OSError, ValueError, TypeError, KeyError):
        return None


def play_offline(game, yes):
    """From the next start of the game on. Raises OSError where Windows does not let us write."""
    path = os.path.join(os.path.dirname(game), FOLDER, "data", OFFLINE)
    if yes:
        with open(path, "w", encoding="utf-8") as f:
            f.write("While this file is here, PES 2019 starts without the online part. The setup program makes and removes it.\n")
    else:
        _remove(path)


def installed_version(game):
    """The version in the game's folder: (0, 4, 0), or () for one before that or none."""
    return windows.file_version(os.path.join(os.path.dirname(game), FOLDER, PROGRAM)) if game else ()


def known_name(game=""):
    """The name chosen at an earlier install, or ""."""
    try:
        path = friends_file(os.path.join(os.path.dirname(game), FOLDER, "data") if game else "")
        return open_friends(path).name if os.path.exists(path) else ""
    except (OSError, ValueError, KeyError):
        return ""


def start():
    """The setup window. The installed program can't replace or remove itself, so it opens a copy of itself."""
    from . import window
    here = os.path.dirname(sys.executable)
    if windows.FROZEN and os.path.basename(here).lower() == FOLDER:
        for old in glob.glob(os.path.join(tempfile.gettempdir(), "pes19-setup-*")):      # copies of earlier times
            shutil.rmtree(old, ignore_errors=True)
        copy = os.path.join(tempfile.mkdtemp(prefix="pes19-setup-"), "PES19-Online-Setup.exe")
        shutil.copyfile(sys.executable, copy)
        subprocess.Popen([copy, "--setup", os.path.join(os.path.dirname(here), windows.GAME_EXE)], env=windows._clean_start())
        return
    told = len(sys.argv) == 3 and sys.argv[1] in ("--setup", "--setup-update")
    window.main(sys.argv[2] if told else "", update=told and sys.argv[1] == "--setup-update")
