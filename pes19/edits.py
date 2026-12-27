"""Stock players while online, the person's own edits afterwards.

The game keeps edited players and squads in one file, EDIT00000000, in
Documents/KONAMI/PRO EVOLUTION SOCCER 2019/<number>/save. Without it the game
loads the players it shipped with. So while a launcher is connected that file
waits in a folder beside "save". It goes back once no launcher is connected and
the game has closed.

The file is somebody's work, so:

- It is only ever renamed, within one disk. Windows does that fully or not at all.
- A checked safety copy comes first. No copy, no move.
- Nothing is overwritten or deleted. A second version gets a name of its own.
- Someone always puts it back: the launcher, or a guard process that outlives
  it, or Windows at the next sign-in, or the next start of the launcher.
"""
import glob
import hashlib
import logging
import os
import re
import time

from . import windows

log = logging.getLogger("pes19")
GAME_FOLDER = os.path.join("KONAMI", "PRO EVOLUTION SOCCER 2019")
SAVE, ASIDE, COPIES = "save", "Edited players (PES19 Online)", "Safety copies"
EDIT_FILE = re.compile(r"EDIT[0-9A-F]{8}", re.I)
KEEP = 5                          # safety copies of each file; second versions are never removed
NOTE = """These are your edited players, looked after by PES19 Online.

While you play online the game must load its own stock players, so your edit
file (EDIT00000000) waits here. It goes back to the "save" folder by itself
after you disconnect and close the game, or when you next sign in to Windows.

To put it back by hand: close the game, then move EDIT00000000 from this folder
to the "save" folder next to it.

"Safety copies" holds earlier copies. To use one, rename it to EDIT00000000 and
put it in the "save" folder. PES19 Online never needs them; delete them if you like.
"""


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class Edits:
    def __init__(self, program, system=windows):
        self.program, self.system = program, system
        self.root = os.path.join(system.documents(), GAME_FOLDER)
        key = hashlib.sha256(os.path.normcase(os.path.abspath(self.root)).encode()).hexdigest()[:16]
        # Named Windows objects: they vanish with the process that holds them, however it ends.
        self.lock, self.online, self.guarded = (f"Local\\PES19-Online-{x}-{key}" for x in ("lock", "online", "guard"))
        self._connected = self._armed = None

    # --- where things are ----------------------------------------------------

    def loaded(self):
        """Would the game load edited players now?"""
        return bool(self._find(SAVE))

    def stock_session(self):
        """Is someone keeping the edited players away at the moment?"""
        return self.system.signalled(self.online)

    def _find(self, folder):
        found = []
        for path in glob.glob(os.path.join(glob.escape(self.root), "*", folder, "EDIT*")):
            if EDIT_FILE.fullmatch(os.path.basename(path)) and os.path.isfile(path):
                found.append(path)
        return sorted(found)

    @staticmethod
    def _other(path, folder):
        return os.path.join(os.path.dirname(os.path.dirname(path)), folder, os.path.basename(path))

    def _copies(self, path):
        folder = os.path.join(os.path.dirname(self._other(path, ASIDE)), COPIES)
        os.makedirs(folder, exist_ok=True)
        return folder

    def second_versions(self):
        """Edit files made while the real one was away. Kept, never used by us."""
        return sorted(glob.glob(os.path.join(glob.escape(self.root), "*", ASIDE, COPIES, "EDIT* second version*")))

    # --- moving --------------------------------------------------------------

    def _copy(self, path):
        folder = self._copies(path)
        with open(os.path.join(os.path.dirname(folder), "READ ME.txt"), "w", encoding="utf-8") as f:
            f.write(NOTE)
        name, mark = os.path.basename(path), digest(path)
        copies = glob.glob(os.path.join(glob.escape(folder), f"{name} copy *"))
        for unfinished in [c for c in copies if c.endswith(".new")]:
            os.remove(unfinished)
            copies.remove(unfinished)
        for old in copies:
            if old.endswith(mark[:12]) and digest(old) == mark:
                os.utime(old)
                return
        target = os.path.join(folder, f"{name} copy {time.strftime('%Y-%m-%d')} {mark[:12]}")
        with open(path, "rb") as source, open(target + ".new", "wb") as copy:
            while block := source.read(1 << 20):
                copy.write(block)
            copy.flush()
            os.fsync(copy.fileno())
        if digest(target + ".new") != mark:
            raise OSError("the safety copy of your edited players came out different")
        os.replace(target + ".new", target)
        for old in sorted(copies, key=os.path.getmtime, reverse=True)[KEEP - 1:]:
            os.remove(old)

    def _set_apart(self, path):
        """Give a second version a name that nothing uses, next to the safety copies."""
        folder = self._copies(path)
        name = f"{os.path.basename(path)} second version {time.strftime('%Y-%m-%d %H.%M.%S')}"
        target, number = os.path.join(folder, name), 1
        while os.path.exists(target):
            number += 1
            target = os.path.join(folder, f"{name} ({number})")
        os.rename(path, target)
        log.warning("two versions of the edited players; one is kept as %s", target)

    def _put_aside(self, path):
        self._copy(path)
        aside = self._other(path, ASIDE)
        if os.path.exists(aside):                  # the real one is already away, so this was made since
            self._set_apart(path)
        else:
            os.rename(path, aside)                 # os.rename never overwrites on Windows
            log.info("edited players set aside: %s", path)

    def _put_back(self, aside):
        path = self._other(aside, SAVE)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path):
            self._set_apart(path)
        os.rename(aside, path)
        log.info("edited players put back: %s", path)

    # --- who puts it back -----------------------------------------------------

    def _arm(self, program):
        try:
            self.system.at_next_sign_in(program)
        except OSError as error:                   # the guard and the next start remain
            log.warning("sign-in entry: %s", error)
        self._armed = bool(program)

    def _protect(self):
        """Before anything moves, make sure it comes back even if we do not live to do it."""
        self._arm(self.program)
        if self.system.signalled(self.guarded):
            return
        self.system.start_guard(self.program)
        deadline = time.monotonic() + 25
        while not self.system.signalled(self.guarded):
            if time.monotonic() > deadline:
                raise OSError("the program that looks after your edited players did not start")
            time.sleep(0.05)

    def settle(self, guard=None):
        """Bring the files in line with whether anyone is connected. Safe to call at any time.

        Returns "stock" (set aside), "restart" (the game has the edits loaded),
        "waiting" (they go back when the game closes) or "" (nothing to do).
        """
        with self.system.exclusive(self.lock):
            online = self.system.signalled(self.online)
            wrong = self._find(SAVE if online else ASIDE)
            running = bool(wrong) and self.system.game_running()
            if online and wrong and not running:
                if guard is None:
                    self._protect()
                for path in wrong:
                    self._put_aside(path)
            elif not online and wrong and not running:
                for path in wrong:
                    self._put_back(path)
            away = self._find(ASIDE)
            if away and guard and not self._armed:
                self._arm(self.program)
            elif away and guard is None and not self.system.signalled(self.guarded):
                try:
                    self._protect()                # the guard was killed
                except OSError as error:
                    log.warning("guard: %s", error)
            elif not away:
                if self._armed is not False:
                    self._arm(None)
                if guard and not online:
                    guard.close()                  # inside the lock, so nobody counts on it any more
            if online:
                return "restart" if running else "stock" if away else ""
            return "waiting" if away else ""

    def connect(self):
        """From now on the game must load stock players. Raises OSError if that can't be arranged."""
        if self._connected is None:
            self._connected = self.system.Signal(self.online)
        return self.settle()

    def disconnect(self):
        if self._connected:
            self._connected.close()
            self._connected = None
        return self.settle()

    def guard(self):
        """A process of its own that outlives the launcher, until the edits are back."""
        me = self.system.Signal(self.guarded)
        if me.existed:
            me.close()
            return
        pause = 0.5
        while me.open:
            try:
                self.settle(guard=me)
                pause = 0.5
            except Exception as error:             # such as a virus scanner holding the file: try again
                log.warning("edited players: %s", error)
                pause = min(pause * 2, 10)
            if me.open:
                time.sleep(pause)
