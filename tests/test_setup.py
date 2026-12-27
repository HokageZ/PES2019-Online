"""Installing adds, uninstalling leaves the folder byte for byte as it was."""
import hashlib
import os
import struct
import tempfile
import threading
import time
import unittest
from unittest import mock

from pes19 import setup, windows
from pes19.edits import ASIDE, SAVE, Edits

PROGRAM = b"MZ the mod itself"


def snapshot(folder):
    found = {}
    for where, folders, files in os.walk(folder):
        for name in folders:
            found[os.path.relpath(os.path.join(where, name), folder)] = "folder"
        for name in files:
            path = os.path.join(where, name)
            with open(path, "rb") as f:
                found[os.path.relpath(path, folder)] = hashlib.sha256(f.read()).hexdigest(), os.path.getmtime(path)
    return found


class StandIn(unittest.TestCase):
    """A folder that looks like the game's."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder, self.program = os.path.join(tmp.name, "PES 2019"), os.path.join(tmp.name, "setup.exe")
        os.makedirs(os.path.join(self.folder, "Data"))
        self.game = os.path.join(self.folder, windows.GAME_EXE)
        self.write(self.game, b"MZ".ljust(0x3C, b"\0") + struct.pack("<I", 0x80) + bytes(0x40) + b"PE\0\0" + bytes(4) +
                   struct.pack("<I", setup.GAME_VERSION))
        self.write(os.path.join(self.folder, "Data", "dt00.cpk"), b"football")
        self.write(self.program, PROGRAM)
        self.write(os.path.join(tmp.name, "winhttp.dll"), b"MZ" + setup.OURS)
        self.running = False
        for target, name, value in ((windows, "game_running", lambda: self.running), (setup, "bundled", lambda n: os.path.join(tmp.name, n))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        env = mock.patch.dict(os.environ, {"PES19_DOCUMENTS": os.path.join(tmp.name, "docs"), "LOCALAPPDATA": os.path.join(tmp.name, "local"),
                                           "PES19_PROFILE": os.path.join(tmp.name, "profile")})
        self.profile = os.path.join(tmp.name, "profile", "friends.json")
        env.start()
        self.addCleanup(env.stop)
        self.before = snapshot(self.folder)

    def write(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)

    def install(self, name="Omar"):
        setup.install(self.game, name, self.program)


class Setup(StandIn):
    def refused(self, words):
        before = snapshot(self.folder)
        with self.assertRaisesRegex(setup.Problem, words):
            self.install()
        self.assertEqual(snapshot(self.folder), before)

    def test_install_only_adds_and_uninstall_restores(self):
        self.install()
        after = snapshot(self.folder)
        self.assertEqual({k: after[k] for k in self.before}, self.before)
        self.assertEqual({k for k in after if k not in self.before},
                         {"winhttp.dll", "pes19-online", "pes19-online\\data", "pes19-online\\PES19-Online.exe"})
        self.assertTrue(setup.installed(self.game))
        self.assertFalse(setup.offline(self.game))
        for on in True, True, False, False, True:
            setup.play_offline(self.game, on)
            self.assertEqual(setup.offline(self.game), on)
        self.install()                                        # an update leaves the choice alone
        self.assertTrue(setup.offline(self.game))
        for name in ("helper.log", "helper.log.1", "addon.log", "edits.log"):
            self.write(os.path.join(self.folder, "pes19-online", "data", name), b"log")
        self.assertEqual(setup.uninstall(self.game), "")
        self.assertEqual(snapshot(self.folder), self.before)
        self.assertFalse(setup.installed(self.game))

    def test_update_keeps_the_friend_code(self):
        self.install()
        path = self.profile
        with open(path, encoding="utf-8") as f:
            first = f.read()
        self.assertEqual(setup.known_name(self.game), "Omar")
        self.install("Omar S")
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), first.replace("Omar", "Omar S"))

    def test_uninstall_keeps_the_friends_for_next_time_or_not(self):
        self.install()
        with open(self.profile, encoding="utf-8") as f:
            first = f.read()
        setup.uninstall(self.game)
        self.assertEqual(setup.known_name(), "Omar")
        self.install()
        with open(self.profile, encoding="utf-8") as f:
            self.assertEqual(f.read(), first)
        setup.uninstall(self.game, keep_friends=False)
        self.assertFalse(os.path.exists(os.path.dirname(self.profile)))
        self.assertEqual(setup.known_name(), "")

    def test_friends_of_version_0_1_move_out_of_the_game_folder(self):
        self.install()
        old = os.path.join(self.folder, "pes19-online", "data", "friends.json")
        os.replace(self.profile, old)
        with open(old, encoding="utf-8") as f:
            first = f.read()
        self.assertEqual(setup.known_name(self.game), "Omar")
        self.install()
        self.assertFalse(os.path.exists(old))
        with open(self.profile, encoding="utf-8") as f:
            self.assertEqual(f.read(), first)

    def test_refusals_change_nothing(self):
        self.write(os.path.join(self.folder, "winhttp.dll"), b"MZ another mod")
        self.refused("Another mod")
        with self.assertRaises(setup.Problem):
            setup.uninstall(self.game)
        os.remove(os.path.join(self.folder, "winhttp.dll"))
        self.running = True
        self.refused("running")
        self.running = False
        self.write(self.game, b"MZ".ljust(0x3C, b"\0") + struct.pack("<I", 0x80) + bytes(0x40) + b"PE\0\0" + bytes(8))
        self.refused("another version")
        self.write(self.game, b"nonsense")
        self.refused("another version")
        os.remove(self.game)
        self.refused("Choose")

    def test_uninstall_leaves_what_others_put_there(self):
        self.install()
        self.write(os.path.join(self.folder, "pes19-online", "my notes.txt"), b"mine")
        setup.uninstall(self.game)
        self.assertEqual(set(snapshot(self.folder)) - set(self.before), {"pes19-online", "pes19-online\\my notes.txt"})

    def test_uninstall_brings_edited_players_back_first(self):
        self.install()
        root = os.path.join(Edits("x").root, "7")
        self.write(os.path.join(root, ASIDE, "EDIT00000000"), b"my players")
        with mock.patch.object(windows, "start_guard"), mock.patch.object(windows, "signalled", return_value=False):
            self.assertEqual(setup.uninstall(self.game), os.path.join(root, ASIDE))
        with open(os.path.join(root, SAVE, "EDIT00000000"), "rb") as f:
            self.assertEqual(f.read(), b"my players")

    def test_waits_for_a_helper_that_is_closing(self):
        self.install()
        busy = open(os.path.join(self.folder, "pes19-online", "PES19-Online.exe"), "rb")
        threading.Thread(target=lambda: (time.sleep(0.6), busy.close())).start()
        self.install()
        setup.uninstall(self.game)
        self.assertEqual(snapshot(self.folder), self.before)
