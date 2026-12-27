"""Updates: what is taken for a new version, loading it, and putting it in place."""
import hashlib
import io
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

from pes19 import VERSION, helper, setup, update, windows
from pes19.edits import Edits
from pes19.friends import Friends

from .test_edits import System
from .test_setup import StandIn, snapshot

NEW = b"MZ the next version" * 9000


class Page:
    """The project's page, with one release."""

    def __init__(self, version="99.0.0", program=NEW, **said):
        self.program, self.asked = program, []
        self.details = {"version": version, "size": len(NEW), "sha256": hashlib.sha256(NEW).hexdigest(), **said}

    def open(self, address):
        self.asked.append(address.removeprefix(update.PAGE))
        return io.BytesIO(json.dumps(self.details).encode() if address.endswith(update.DETAILS) else self.program)


class Updates(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = os.path.join(tmp.name, "update")
        self.updater = update.Updater(self.folder)

    def page(self, *args, **more):
        page = Page(*args, **more)
        patch = mock.patch.object(update, "_open", page.open)
        patch.start()
        self.addCleanup(patch.stop)
        return page

    def test_a_new_version_is_loaded_once(self):
        page = self.page()
        self.assertTrue(self.updater.load())
        self.assertEqual((self.updater.ready, self.updater.loading, self.updater.share), (True, False, 1.0))
        with open(self.updater.path, "rb") as f:
            self.assertEqual(f.read(), NEW)
        self.assertEqual(os.listdir(self.folder), [update.PROGRAM])
        self.assertTrue(self.updater.load())
        after_a_restart = update.Updater(self.folder)
        self.assertTrue(after_a_restart.load())                                        # whole, so not loaded again
        self.assertEqual(page.asked, ["latest/download/update.json", "download/v99.0.0/PES19-Online-Setup.exe"] + ["latest/download/update.json"] * 2)

    def test_only_newer_versions_count(self):
        for version in (VERSION, "0.0.1"):
            os.makedirs(self.folder, exist_ok=True)
            page = self.page(version)
            self.assertFalse(self.updater.load())
            self.assertFalse(self.updater.ready)
            self.assertEqual(page.asked, ["latest/download/update.json"])
            self.assertFalse(os.path.exists(self.folder))                              # tidied up after the last update
        self.assertTrue(update.Release("0.10.0", 1, "").newer("0.9.9"))

    def test_anything_else_is_not_installed(self):
        for program in (NEW[:-1], NEW + b"x", NEW * 50, b"", NEW.replace(b"next", b"evil")):
            page = self.page(program=program)
            with self.assertRaises(ValueError):
                self.updater.load()
            self.assertEqual((self.updater.ready, self.updater.loading, os.listdir(self.folder)), (False, False, []))
            self.assertFalse(self.updater.install("x"))
            self.assertLessEqual(len(page.asked), 2)
        self.page()
        self.updater.load()
        with open(self.updater.path, "ab") as f:                                       # changed after it was loaded
            f.write(b"!")
        with mock.patch.object(update.subprocess, "Popen") as started:
            self.assertFalse(self.updater.install("x"))
            started.assert_not_called()

    def test_descriptions_that_make_no_sense(self):
        for said in ({"version": "99"}, {"version": 99}, {"version": "99.0.0/../../x"}, {"version": "٩٩.0.0"}, {"size": "5"}, {"size": True}, {"size": -1},
                     {"size": 1 << 40}, {"sha256": "ab"}, {"sha256": None}, {"sha256": "Z" * 64}):
            with self.subTest(said), self.assertRaises(ValueError):
                self.page(**said)
                self.updater.load()
        for raw in (b"[]", b"", b"<html>", b"\xff"):
            with self.subTest(raw), mock.patch.object(update, "_open", lambda a, raw=raw: io.BytesIO(raw)), self.assertRaises(ValueError):
                self.updater.load()

    def test_never_without_encryption(self):
        request = urllib.request.Request("https://github.com/x")
        with self.assertRaises(urllib.error.URLError):
            update._StayEncrypted().redirect_request(request, None, 302, "", {}, "http://github.com/x")
        self.assertEqual(update._StayEncrypted().redirect_request(request, None, 302, "", {}, "https://a.b/x").full_url, "https://a.b/x")
        self.assertTrue(update.PAGE.startswith("https://github.com/HokageZ/pes2019-online/"))

    def test_waits_during_a_match_and_stops_when_told(self):
        self.page()
        self.updater.paused = True
        result = []

        def load():
            try:
                result.append(self.updater.load())
            except OSError as error:
                result.append(str(error))
        for stop in False, True:
            thread = threading.Thread(target=load)
            thread.start()
            time.sleep(0.4)
            self.assertTrue(self.updater.loading)
            self.assertLess(self.updater.share, 1)
            if stop:
                self.updater.stop()
            else:
                self.updater.paused = False
            thread.join(5)
            self.updater.paused, self.updater.release = True, None
            if not stop:
                os.remove(self.updater.path)
        self.assertEqual(result, [True, "stopped while loading"])

    def test_looks_by_itself_and_again_when_asked(self):
        looks = []
        self.updater.load = lambda: looks.append(1) or (_ for _ in ()).throw(OSError("no internet"))
        self.updater.start(0)
        for count in 1, 2:
            end = time.monotonic() + 3
            while len(looks) < count and time.monotonic() < end:
                time.sleep(0.01)
            self.assertEqual(len(looks), count)
            self.updater.look()
        self.updater.stop()

    def test_the_description_fits_the_program(self):
        path = os.path.join(os.path.dirname(self.folder), "x.exe")
        with open(path, "wb") as f:
            f.write(NEW)
        self.assertEqual(json.loads(update.describe(path, "99.0.0")), Page().details)

    def test_versions_of_programs(self):
        self.assertEqual(windows.file_version(os.path.join(os.environ["SystemRoot"], "explorer.exe"))[0], 10)
        self.assertEqual((windows.file_version(__file__), windows.file_version("no such file")), ((), ()))

    def test_the_choice_is_kept(self):
        path = os.path.join(os.path.dirname(self.folder), "friends.json")
        friends = Friends(path)
        self.assertTrue(Friends(path).updates)
        friends.allow_updates(False)
        self.assertFalse(Friends(path).updates)
        program = os.path.join(os.path.dirname(self.folder), "PES19-Online.exe")
        beside = os.path.join(os.path.dirname(program), "data")
        with mock.patch.object(windows, "FROZEN", True):
            self.assertIsNone(helper.updates(program, beside, path))
            friends.allow_updates(True)
            self.assertEqual(helper.updates(program, beside, path).folder, os.path.join(beside, "update"))
            self.assertIsNone(helper.updates(program, r"C:\Users\x\PES19 Online", path))   # a folder we may not write to


class InPlace(StandIn):
    def setUp(self):
        super().setUp()
        self.install()
        self.there = os.path.join(self.folder, setup.FOLDER, setup.PROGRAM)
        self.next = os.path.join(os.path.dirname(self.program), "next.exe")
        self.write(self.next, NEW)
        self.write(setup.bundled(setup.ADDON), b"MZ next" + setup.OURS)
        self.versions = {NEW: (0, 5, 0)}
        patch = mock.patch.object(windows, "file_version", lambda path: self.versions.get(self.read(path), ()))
        patch.start()
        self.addCleanup(patch.stop)

    @staticmethod
    def read(path):
        with open(path, "rb") as f:
            return f.read()

    def test_takes_the_place_of_an_older_one(self):
        self.assertTrue(setup.update(self.game, self.next))
        self.assertEqual((self.read(self.there), setup.known_name()), (NEW, "Omar"))
        self.assertTrue(self.read(os.path.join(self.folder, setup.ADDON)).startswith(b"MZ next"))
        after = snapshot(self.folder)
        self.assertFalse(setup.update(self.game, self.next))                           # the same
        self.assertFalse(setup.update(self.game, self.program))                        # an older one
        self.assertEqual(snapshot(self.folder), after)
        self.write(os.path.join(self.folder, setup.FOLDER, "data", setup.UPDATES, update.PROGRAM), NEW)
        self.write(os.path.join(self.folder, setup.FOLDER, "data", "update.log"), b"updated")
        setup.uninstall(self.game)
        self.assertEqual(snapshot(self.folder), self.before)
        self.assertFalse(setup.update(self.game, self.next))                           # not back after an uninstall
        self.assertEqual(snapshot(self.folder), self.before)

    def test_both_files_or_none(self):
        installed, replace = snapshot(self.folder), os.replace

        def busy(source, target):
            if target.endswith(setup.ADDON):
                self.running = True                                                    # the game was started just now
                raise PermissionError("in use")
            replace(source, target)
        with mock.patch.object(setup.os, "replace", busy), self.assertRaises(setup.Problem):
            setup.update(self.game, self.next)
        self.assertEqual(snapshot(self.folder), installed)
        self.running = False
        setup.uninstall(self.game)
        with mock.patch.object(setup.os, "replace", busy), self.assertRaises(setup.Problem):
            setup.install(self.game, "Omar", self.next)
        self.assertFalse(setup.installed(self.game) or os.path.exists(self.there))

    def test_waits_for_the_old_program_to_end(self):
        with open(self.there, "rb") as busy:                                           # like a program that still runs
            threading.Timer(0.6, busy.close).start()
            self.assertTrue(setup.update(self.game, self.next))
        self.assertEqual(self.read(self.there), NEW)


class Ready:
    """An updater with a version that is there."""

    def __init__(self, ready=True, loading=False):
        self.ready, self.loading, self.release, self.installed = ready, loading, update.Release("99.0.0", 1, ""), []

    def stop(self):
        self.loading = False

    def install(self, game):
        self.installed.append(game)
        return True


class AfterTheGame(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.system = System(tmp.name)
        self.system.running = False
        for module in helper, setup:                           # other tests may run at the same time
            patch = mock.patch.object(module, "AT_WORK", f"PES19-Online-setup-{os.getpid()}")
            patch.start()
            self.addCleanup(patch.stop)

    def close_game(self, updater, **more):
        h = helper.Helper(r"C:\game\pes19-online\PES19-Online.exe", 1, Edits("x", self.system), self.system, updater)
        for name, value in more.items():
            setattr(h, name, value)
        h._after()
        return updater.installed

    def test_the_update_goes_in_when_the_game_is_closed(self):
        self.assertEqual(self.close_game(Ready()), [os.path.join(r"C:\game", windows.GAME_EXE)])
        self.assertEqual(self.close_game(Ready(ready=False)), [])

    def test_not_while_edited_players_are_away(self):
        edits = mock.Mock(disconnect=lambda: "restart")
        self.assertEqual(self.close_game(Ready(), edits=edits), [])

    def test_it_may_finish_loading(self):
        updater = Ready(ready=False, loading=True)

        def done():
            updater.ready, updater.loading = True, False
        threading.Timer(0.5, done).start()
        self.assertEqual(len(self.close_game(updater)), 1)

    def test_makes_room_for_the_next_game_and_the_setup_program(self):
        def next_game():
            self.system.running = True
        threading.Timer(0.5, next_game).start()
        start = time.monotonic()
        self.assertEqual(self.close_game(Ready(loading=True)), [])
        self.system.running = False
        signal = windows.Signal(setup.AT_WORK)
        try:
            self.assertEqual(self.close_game(Ready(loading=True)), [])
        finally:
            signal.close()
        self.assertLess(time.monotonic() - start, 5)
