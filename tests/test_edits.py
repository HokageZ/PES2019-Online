"""The person's edited players must survive anything: crashes, kills, locked files."""
import ctypes
import glob
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from pes19 import edits as module
from pes19 import windows
from pes19.edits import ASIDE, COPIES, Edits

MINE = os.urandom(3 << 20)        # three megabytes: more than one read when copying
OTHER = b"made while the real one was away"
TREE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PowerCut(BaseException):
    """Everything stops here."""


class Fuse:
    """Stops the program just before its n-th use of the disk."""
    left = None

    @classmethod
    def hook(cls, event, args):
        if cls.left is not None and event in ("open", "os.rename", "os.remove", "os.mkdir", "os.rmdir", "os.utime"):
            cls.left -= 1
            if cls.left < 0:
                cls.left = None
                raise PowerCut()


sys.addaudithook(Fuse.hook)


class System:
    """The real Windows parts, except which folder, whether the game runs, and who guards."""
    Signal, signalled, exclusive = windows.Signal, staticmethod(windows.signalled), staticmethod(windows.exclusive)

    def __init__(self, folder):
        self.folder, self.running, self.armed, self.guards = folder, False, None, []

    def documents(self):
        return self.folder

    def game_running(self):
        return self.running

    def at_next_sign_in(self, program):
        self.armed = program

    def start_guard(self, program):
        self.guards.append(windows.Signal(Edits(program, self).guarded))


class Case(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.join(tmp.name, "Documents [mine]", module.GAME_FOLDER, "292733975847239680")
        self.documents = os.path.join(tmp.name, "Documents [mine]")
        self.save = os.path.join(self.home, "save")
        self.edit = os.path.join(self.save, "EDIT00000000")
        self.aside = os.path.join(self.home, ASIDE, "EDIT00000000")
        os.makedirs(self.save)
        self.write(self.edit, MINE)
        self.write(os.path.join(self.save, "SYSTEM00000000"), b"settings")
        self.system = System(self.documents)
        self.addCleanup(lambda: [g.close() for g in self.system.guards])

    def write(self, path, data):
        with open(path, "wb") as f:
            f.write(data)

    def read(self, path):
        with open(path, "rb") as f:
            return f.read()

    def all_files(self):
        return [p for p in glob.glob(os.path.join(glob.escape(self.home), "**"), recursive=True) if os.path.isfile(p)]

    def holds(self, data):
        return any(self.read(p) == data for p in self.all_files())


class Moving(Case):
    def test_away_while_online_and_back_afterwards(self):
        before = os.stat(self.edit)
        edits = Edits("x", self.system)
        self.assertEqual(edits.connect(), "stock")
        self.assertEqual(os.listdir(self.save), ["SYSTEM00000000"])      # the game finds no edits
        self.assertEqual(self.read(self.aside), MINE)
        self.assertEqual((self.system.armed, len(self.system.guards)), ("x", 1))
        self.system.running = True
        self.assertEqual(edits.connect(), "stock")
        self.assertEqual(edits.disconnect(), "waiting")                   # the game still runs
        self.assertFalse(os.path.exists(self.edit))
        self.system.running = False                                       # closed or crashed: the same
        self.assertEqual(edits.settle(), "")
        after = os.stat(self.edit)
        self.assertEqual((after.st_ino, after.st_mtime_ns), (before.st_ino, before.st_mtime_ns))   # the very same file
        self.assertEqual(self.read(self.edit), MINE)
        self.assertIsNone(self.system.armed)

    def test_nothing_to_do_without_edits(self):
        os.remove(self.edit)
        edits = Edits("x", self.system)
        self.assertEqual((edits.connect(), edits.disconnect()), ("", ""))
        self.assertEqual((os.listdir(self.home), self.system.guards), (["save"], []))
        shutil.rmtree(self.documents)                                     # the game was never started
        self.assertEqual((edits.connect(), edits.disconnect()), ("", ""))

    def test_open_game_is_left_alone(self):
        self.system.running = True
        edits = Edits("x", self.system)
        self.assertEqual(edits.connect(), "restart")
        self.assertEqual(self.read(self.edit), MINE)
        self.system.running = False
        self.assertEqual(edits.settle(), "stock")
        self.assertEqual(edits.disconnect(), "")
        self.assertEqual(self.read(self.edit), MINE)

    def test_second_version_is_kept_too(self):
        edits = Edits("x", self.system)
        edits.connect()
        self.write(self.edit, OTHER)                                      # saved in the game while online
        self.assertEqual(edits.settle(), "stock")
        self.assertFalse(os.path.exists(self.edit))
        self.write(self.edit, OTHER + b"2")
        self.assertEqual(edits.disconnect(), "")
        self.assertEqual(self.read(self.edit), MINE)
        self.assertEqual(sorted(self.read(p) for p in edits.second_versions()), [OTHER, OTHER + b"2"])

    def test_locked_file_changes_nothing(self):
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.restype = ctypes.c_void_p
        kernel32.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                         ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel32.CreateFileW(self.edit, 0x80000000, 1, None, 3, 0, None)      # others may read, not move
        edits = Edits("x", self.system)
        with self.assertRaises(OSError):
            edits.connect()
        self.assertEqual(self.read(self.edit), MINE)
        kernel32.CloseHandle(handle)
        self.assertEqual(edits.settle(), "stock")
        self.assertEqual(edits.disconnect(), "")

    def test_no_guard_no_move(self):
        self.system.start_guard = lambda program: None
        clock = iter(range(0, 10000, 10))
        real, module.time.monotonic = module.time.monotonic, lambda: next(clock)
        try:
            with self.assertRaises(OSError):
                Edits("x", self.system).connect()
        finally:
            module.time.monotonic = real
        self.assertEqual(self.read(self.edit), MINE)

    def test_bad_copy_no_move(self):
        real, answers = module.digest, iter("abcdefgh")
        module.digest = lambda path: next(answers)
        try:
            with self.assertRaises(OSError):
                Edits("x", self.system).connect()
        finally:
            module.digest = real
        self.assertEqual(self.read(self.edit), MINE)

    def test_safety_copies(self):
        edits = Edits("x", self.system)
        for n in range(8):
            self.write(self.edit, b"version %d" % n)
            for _ in range(2):                                            # the same edits are copied once
                edits.connect()
                edits.disconnect()
        copies = glob.glob(os.path.join(glob.escape(self.home), ASIDE, COPIES, "*"))
        self.assertEqual(sorted(self.read(c) for c in copies), [b"version %d" % n for n in range(3, 8)])

    def test_two_launchers(self):
        one, two = Edits("x", self.system), Edits("x", self.system)
        self.assertEqual((one.connect(), two.connect()), ("stock", "stock"))
        self.assertEqual(one.disconnect(), "stock")                       # the other one still needs them away
        self.assertEqual(two.disconnect(), "")
        self.assertEqual(self.read(self.edit), MINE)


class PowerCuts(Case):
    def cut_everywhere(self, prepare, act):
        """Stop at every use of the disk in turn; the edits must exist at that moment and come back."""
        cuts = 0
        for n in range(500):
            shutil.rmtree(self.home)
            os.makedirs(self.save)
            self.write(self.edit, MINE)
            edits = Edits("x", self.system)
            others = prepare(edits)
            Fuse.left = n
            try:
                act(edits)
            except PowerCut:
                cuts += 1
            finished, Fuse.left = Fuse.left is not None, None
            if edits._connected:                                          # Windows closes what a dead program held
                edits._connected.close()
            self.assertTrue(self.holds(MINE), f"lost at step {n}")
            self.assertEqual(Edits("x", self.system).settle(), "", f"step {n}")      # the next start, or sign-in
            self.assertEqual(self.read(self.edit), MINE, f"step {n}")
            for other in others:
                self.assertTrue(self.holds(other), f"second version lost at step {n}")
            self.assertFalse(os.path.exists(self.aside))
            if finished:
                return cuts
        self.fail("never finished")

    def test_while_setting_aside(self):
        self.assertGreater(self.cut_everywhere(lambda e: [], lambda e: e.connect()), 8)

    def test_while_putting_back(self):
        self.assertGreaterEqual(self.cut_everywhere(lambda e: e.connect() and [], lambda e: e.disconnect()), 1)

    def test_with_a_second_version(self):
        def prepare(edits):
            edits.connect()
            self.write(self.edit, OTHER)
            return [OTHER]
        self.assertGreaterEqual(self.cut_everywhere(prepare, lambda e: e.disconnect()), 2)
        self.assertGreaterEqual(self.cut_everywhere(prepare, lambda e: e.settle()), 5)


class RealProcesses(Case):
    """A launcher and its guard as real programs, and a stand-in for the game."""

    def setUp(self):
        super().setUp()
        self.game = os.path.join(self.documents, f"PES19-test-{os.getpid()}.exe")
        shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), self.game)
        self.env = {**os.environ, "PES19_DOCUMENTS": self.documents, "PES19_GAME_EXE": os.path.basename(self.game)}
        self.watch = Edits("x", self.system)                              # only used to look
        self.addCleanup(self.until, lambda: not windows.signalled(self.watch.guarded), "guard gone")

    def until(self, test, what, limit=15):
        end = time.monotonic() + limit
        while not test():
            self.assertLess(time.monotonic(), end, what)
            time.sleep(0.05)

    def play(self):
        game = subprocess.Popen([self.game, "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL)
        self.addCleanup(lambda: (game.kill(), game.wait()))
        return game

    def launcher(self):
        code = ("import time; from pes19.edits import Edits; e = Edits('x'); print(e.connect(), flush=True); time.sleep(60)")
        launcher = subprocess.Popen([sys.executable, "-c", code], cwd=TREE, env=self.env, stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (launcher.kill(), launcher.wait(), launcher.stdout.close()))
        return launcher, launcher.stdout.readline().strip()

    def test_launcher_killed_while_playing_then_the_game_crashes(self):
        launcher, state = self.launcher()
        self.assertEqual(state, "stock")
        self.assertFalse(os.path.exists(self.edit))
        game = self.play()
        launcher.kill()
        launcher.wait()
        time.sleep(1.5)
        self.assertFalse(os.path.exists(self.edit))                       # never under a running game
        game.kill()
        self.until(lambda: os.path.exists(self.edit), "edits back")
        self.assertEqual(self.read(self.edit), MINE)

    def test_new_launcher_takes_over_from_a_killed_one(self):
        first, _ = self.launcher()
        game = self.play()
        first.kill()
        first.wait()
        second, state = self.launcher()
        self.assertEqual(state, "stock")
        game.kill()
        time.sleep(1.5)
        self.assertFalse(os.path.exists(self.edit))                       # the new one is connected
        second.kill()
        self.until(lambda: os.path.exists(self.edit), "edits back")
        self.assertEqual(self.read(self.edit), MINE)

    def test_many_at_once(self):
        """Threads that connect and disconnect all the time never lose or double the file."""
        def churn():
            mine = Edits("x", self.system)
            for _ in range(15):
                mine.connect()
                mine.disconnect()
        threads = [threading.Thread(target=churn) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.watch.settle()
        self.assertEqual(self.read(self.edit), MINE)
        self.assertEqual(self.watch.second_versions(), [])
        for guard in self.system.guards:
            guard.close()


if __name__ == "__main__":
    unittest.main()
