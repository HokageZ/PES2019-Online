"""The helper beside the game: serving it, and the edited players around a restart."""
import asyncio
import json
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

from pes19 import helper, windows
from pes19.client import SimulatedPlayer
from pes19.edits import ASIDE, SAVE, Edits
from tests.helpers import STOCK
from tests.test_edits import MINE
from tests.test_edits import System as Files


class System(Files):
    """Windows with one game that the test starts and closes."""

    def __init__(self, folder):
        super().__init__(folder)
        self.started, self.closed = [], threading.Event()

    def open_game(self):
        self.running = True
        self.closed.clear()

    def wait_for_end(self, pid):
        self.closed.wait(20)

    def end_program(self, pid):
        self.running = False
        self.closed.set()

    def start_game(self, path):
        self.started.append((path, Edits("x", self).loaded()))


class Node:
    """No friend network here."""

    def __init__(self, key, on_channel):
        self.address = key

    async def start(self):
        return self

    async def stop(self):
        pass


class Clipboard:
    def copy(self, text):
        return True

    def paste(self):
        return ""


class Command(unittest.TestCase):
    def test_what_the_add_on_asks_for(self):
        """See start_helper in addon.cpp."""
        from pes19 import __main__ as program
        for given, wanted in ((["77"], (77, False)), (["77", "offline"], (77, True))):
            with mock.patch("sys.argv", ["x", "--helper", *given]), mock.patch.object(helper, "main", return_value=5) as called:
                self.assertEqual(program.main(), 5)
            self.assertEqual(called.call_args.args[1:], wanted)


class DuringAMatch(unittest.IsolatedAsyncioTestCase):
    async def test_nothing_else_uses_the_line(self):
        class Wifi:
            def __init__(self):
                self.done = []

            def calm(self):
                self.done.append("calm")
                if len(self.done) > 2:
                    raise OSError("no Wi-Fi in this Windows")
                return 1

            def usual(self):
                self.done.append("usual")

        state, updater, wifi = ["ONLINE"], mock.Mock(), Wifi()
        server = mock.Mock(about=lambda: {"state": state[0]})
        real = asyncio.sleep
        with mock.patch.object(helper.asyncio, "sleep", lambda seconds: real(0.001)):
            task = asyncio.create_task(helper.care_for(server, updater, wifi))
            for now, paused in (("ONLINE", False), ("PLAYING", True), ("HOSTING", False), ("PLAYING", True), ("ONLINE", False)):
                state[0] = now
                await real(0.05)
                self.assertEqual((updater.paused, task.done()), (paused, False), now)
            task.cancel()
        self.assertEqual(wifi.done, ["calm", "usual", "calm", "usual"])

    def test_the_line_for_the_setup_program(self):
        with tempfile.TemporaryDirectory() as folder:
            helper.note_line(folder, {"delay": 44})
            helper.note_line(folder, {"delay": 45})
            with open(os.path.join(folder, "line.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"delay": 45})
            self.assertEqual(os.listdir(folder), ["line.json"])
            helper.note_line(os.path.join(folder, "gone"), {})              # nothing to write into: only a line in the log

    def test_the_clock_is_exact(self):
        async def wait():
            loop, start = asyncio.get_running_loop(), time.perf_counter()
            done = loop.create_future()
            loop.call_later(0.008, done.set_result, None)
            for _ in range(5):                                 # other events do not set it off early
                loop.call_soon(lambda: None)
                await asyncio.sleep(0)
            await done
            return time.perf_counter() - start
        self.assertGreaterEqual(asyncio.run(wait(), loop_factory=windows.Loop), 0.0079)

    def test_wifi_without_an_adapter_or_with_one(self):
        wifi = windows.Wifi()
        self.assertGreaterEqual(wifi.calm(), 0)
        self.assertEqual(wifi.calm(), 0)
        wifi.usual()
        wifi.usual()


class HelperCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.system, self.data = System(tmp.name), os.path.join(tmp.name, "data")
        os.makedirs(self.data)
        self.save = os.path.join(Edits("x", self.system).root, "1", SAVE, "EDIT00000000")
        self.aside = os.path.join(Edits("x", self.system).root, "1", ASIDE, "EDIT00000000")
        os.makedirs(os.path.dirname(self.save))
        for name, value in (("HERE", "127.0.0.21"), ("HANDOVER", 1)):
            patch = mock.patch.object(helper, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def edited(self):
        with open(self.save, "wb") as f:
            f.write(MINE)

    def start(self, offline=False):
        self.system.open_game()
        self.helper = helper.Helper(r"C:\game\pes19-online\PES19-Online.exe", 1, Edits("x", self.system), self.system, offline=offline)
        return asyncio.create_task(self.helper.run(os.path.join(self.data, "friends.json"), node=Node, clipboard=Clipboard))

    async def online(self):
        """Go online like the game does; returns the names in the lobby list."""
        for _ in range(100):
            player = SimulatedPlayer("100000000000001", STOCK["player_sum"], STOCK["entry_sum"])
            try:
                self.assertEqual(await player.go_online("127.0.0.21", 10000), "NOERR")
                break
            except OSError:
                await asyncio.sleep(0.05)
        rows = (await player.menu.ask("CMD_GET_LOBBYLIST"))["lobby_list"]
        return player, [r["name"] for r in rows]

    def mine(self, path):
        with open(path, "rb") as f:
            return f.read() == MINE

    async def test_normal_players_go_straight_on(self):
        task = self.start()
        player, rows = await self.online()
        self.assertIn("HOST: COPY MY FRIEND CODE", rows)
        await player.menu.close()
        self.system.end_program(1)
        await asyncio.wait_for(task, 15)
        self.assertEqual(self.system.started, [])

    async def test_restart_plays_without_the_edits_and_brings_them_back(self):
        self.edited()
        first = self.start()
        player, rows = await self.online()
        self.assertEqual(rows[0], "RESTART WITH NORMAL PLAYERS")
        self.assertTrue(self.mine(self.save))                      # nothing happens before they choose
        asking = asyncio.create_task(player.menu.ask("CMD_JOIN_LOBBY", lobby_id=3))
        for _ in range(100):
            if self.system.started:
                break
            await asyncio.sleep(0.05)
        self.assertEqual(self.system.started, [(r"C:\game\PES2019.exe", False)])
        self.assertTrue(self.mine(self.aside))
        await asyncio.gather(asking, return_exceptions=True)

        second = self.start()                                      # the new game's own helper
        player, rows = await self.online()
        self.assertIn("HOST: COPY MY FRIEND CODE", rows)
        await asyncio.wait_for(first, 15)
        self.assertTrue(self.mine(self.aside))                     # the first helper leaving changes nothing
        await player.menu.close()
        self.system.end_program(1)                                 # closed or crashed: the same to us
        await asyncio.wait_for(second, 15)
        self.assertTrue(self.mine(self.save))
        self.assertFalse(os.path.exists(self.aside))

    async def test_restart_that_never_opens_brings_them_back(self):
        self.edited()
        task = self.start()
        player, _ = await self.online()
        asking = asyncio.create_task(player.menu.ask("CMD_JOIN_LOBBY", lobby_id=3))
        await asyncio.wait_for(task, 15)
        await asyncio.gather(asking, return_exceptions=True)
        self.assertEqual(len(self.system.started), 1)
        self.assertTrue(self.mine(self.save))

    async def test_edits_left_away_by_a_power_cut_return_after_the_next_game(self):
        os.makedirs(os.path.dirname(self.aside))
        with open(self.aside, "wb") as f:
            f.write(MINE)
        task = self.start()
        await asyncio.sleep(0.3)
        self.assertTrue(self.mine(self.aside))                     # not under a running game
        self.system.end_program(1)
        await asyncio.wait_for(task, 15)
        self.assertTrue(self.mine(self.save))

    async def test_offline_mode_only_looks_after_the_edits(self):
        """No server for the game, nobody can join, but what a crash left away returns."""
        os.makedirs(os.path.dirname(self.aside))
        with open(self.aside, "wb") as f:
            f.write(MINE)
        with mock.patch.object(helper, "serve", side_effect=AssertionError("went online")):
            task = self.start(offline=True)
            await asyncio.sleep(0.3)
            self.assertFalse(task.done())
            self.assertTrue(self.mine(self.aside))
            self.system.end_program(1)
            await asyncio.wait_for(task, 15)
        self.assertTrue(self.mine(self.save))
        self.assertEqual(self.system.started, [])

    async def test_a_helper_that_fails_still_brings_them_back(self):
        os.makedirs(os.path.dirname(self.aside))
        with open(self.aside, "wb") as f:
            f.write(MINE)
        with mock.patch.object(helper, "serve", side_effect=OSError("port in use")):
            task = self.start()
            await asyncio.sleep(0.2)
            self.system.end_program(1)
            with self.assertRaises(OSError):
                await asyncio.wait_for(task, 15)
        self.assertTrue(self.mine(self.save))


del Files
