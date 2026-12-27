"""The setup window, driven with the keyboard's own functions. It is never shown."""
import asyncio
import gc
import json
import os
import time
import unittest
from unittest import mock

from pes19 import RULES, VERSION, net, presence, setup, update, window, windows
from pes19.friends import make_code, my_address

from .test_friends import Clipboard
from .test_setup import StandIn

KARIM = make_code(b"k" * 32, b"s" * 10)


class Driven(StandIn):
    """A window on the stand-in game."""

    def setUp(self):
        super().setUp()
        # Pictures of closed windows must go here and now. If Python tidied up while a window installs
        # in its second thread, each picture would wait a second there for a window that is gone.
        gc.collect()
        gc.disable()
        self.addCleanup(gc.enable)
        self.clipboard = Clipboard()
        self.latest = mock.Mock(side_effect=OSError("no internet"))
        for target, name, value in ((update, "latest", self.latest), (windows, "Clipboard", lambda: self.clipboard), (windows, "search_game", lambda: ""),
                                    (window.tk.Tk, "deiconify", lambda root: None), (window.tk.Tk, "iconify", lambda root: None)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def open(self, game=None, watch=False):
        self.window = w = window.Window(self.game if game is None else game, self.program, watch)
        self.addCleanup(lambda: w.close() if w.root.children is not None and self.alive() else None)
        return w

    def alive(self):
        try:
            return bool(self.window.root.winfo_exists())
        except window.tk.TclError:
            return False

    def until(self, true, seconds=8):
        end = time.monotonic() + seconds
        while not true():
            self.assertLess(time.monotonic(), end, "nothing happened")
            self.window.root.update()
            time.sleep(0.01)

    def shown(self, *texts):
        """Everything written in the window, or whether all these are."""
        c = self.window.canvas
        there = [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]
        return there if not texts else all(any(t in line for line in there) for t in texts)

    def button(self, index):
        """Go to this button of the box on top, and press it."""
        self.window.choose(index)
        self.window.press()

    def ready(self):
        self.install()
        return self.open()


class Pages(Driven):
    def test_install_with_the_keyboard(self):
        w = self.open()
        self.assertTrue(self.shown("INSTALL", "FOUND"))
        w.press()
        self.assertTrue(self.shown("WHAT IS YOUR NAME?"))
        self.assertFalse(setup.installed(self.game))
        w.back()
        w.entry.insert(0, "Omar")
        w.press()
        self.assertTrue(w.busy)
        w.press()                                             # a second Enter while it works does nothing
        self.until(lambda: not w.busy)
        self.assertTrue(setup.installed(self.game))
        self.assertTrue(self.shown("THE MOD IS INSTALLED"))
        w.press()
        self.assertEqual(self.clipboard.text, w.code())
        self.assertTrue(self.shown("YOUR FRIEND CODE IS COPIED"))
        w.press()
        self.assertEqual((w.page, len(w.items), w.layers), ("home", 4, []))

    def test_a_problem_is_told_and_nothing_is_installed(self):
        w = self.open()
        w.entry.insert(0, "Omar")
        self.running = True
        w.press()
        self.until(lambda: not w.busy)
        self.assertTrue(self.shown("THAT DID NOT WORK", "running"))
        self.assertFalse(setup.installed(self.game))

    def test_no_game_found(self):
        w = self.open("")
        self.until(lambda: self.shown("NOT FOUND"))
        w.entry.insert(0, "Omar")
        w.press()
        self.assertTrue(self.shown("WHERE IS YOUR GAME?"))

    def test_friends_are_added_and_removed(self):
        w = self.ready()
        w.move(1, 0)
        w.move(1, 0)
        self.assertEqual(w.at, 2)
        for text, title in (("hello", "NO FRIEND CODE COPIED"), (w.code(), "THAT IS YOUR OWN CODE"), ("mine: " + KARIM, "FRIEND SAVED")):
            self.clipboard.text = text
            w.press()
            self.assertTrue(self.shown(title), title)
            w.back()
        self.assertEqual((w.page, list(setup.friends_of(self.game).known)), ("friends", [b"k" * 32]))
        w.choose(0)
        w.press()
        self.button(1)
        self.assertEqual(setup.friends_of(self.game).known, {})
        self.assertTrue(self.shown("NO FRIENDS YET"))

    def test_a_long_list_scrolls(self):
        w = self.ready()
        for i in range(12):
            w.book.add(bytes([i + 1]) * 32, b"s" * 10)
        w.show("friends")
        self.assertEqual(len(w.items), window.SHOWN + 1)
        w.choose(0)
        for _ in range(3):
            w.scroll(1)
        self.assertEqual((w.first, len(w.items)), (3, window.SHOWN + 1))
        for _ in range(20):
            w.scroll(1)
        self.assertEqual(w.first, 12 - window.SHOWN)

    def test_name_and_new_code(self):
        w = self.ready()
        w.show("options")
        w.press()
        w.entry.delete(0, "end")
        w.entry.insert(0, "عمر")
        w.press()
        self.assertEqual(setup.friends_of(self.game).name, "عمر")
        before = w.code()
        for _ in range(3):
            w.move(0, 1)
        w.press()
        w.press()                                             # BACK is the chosen one
        self.assertEqual(w.code(), before)
        w.press()
        self.button(1)
        self.assertNotEqual(w.code(), before)
        self.assertEqual(self.clipboard.text, w.code())

    def test_offline_mode(self):
        w = self.ready()
        self.assertTrue(self.shown("OFFLINE MODE", "OFF", "INSTALLED"))
        w.move(0, 1)
        self.assertEqual(w.at, 3)
        w.press()
        self.assertTrue(setup.offline(self.game))
        self.assertTrue(self.shown("OFFLINE MODE IS ON", "press OK"))
        w.back()
        self.assertTrue(self.shown("ON", "starts faster"))
        self.assertFalse(self.shown("INSTALLED"))             # the state at the top says OFFLINE MODE
        self.running = True                                   # it counts from the next start, so it may change now
        w.look_around()
        w.choose(3)
        w.press()
        self.assertFalse(setup.offline(self.game))
        self.assertTrue(self.shown("OFFLINE MODE IS OFF", "the next time you start it"))
        w.back()
        with mock.patch.object(setup, "play_offline", side_effect=PermissionError):
            w.press()
        self.assertTrue(self.shown("NOT CHANGED"))
        w.back()
        with mock.patch.object(w, "newer", return_value=True):
            w.press()
        self.assertTrue(self.shown("UPDATE THE MOD FIRST"))
        self.assertFalse(setup.offline(self.game))

    def test_the_last_connection(self):
        w = self.ready()
        self.assertFalse(self.shown("LAST CONNECTION"))
        path = os.path.join(os.path.dirname(self.game), setup.FOLDER, "data", setup.LINE)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        for direct, delay, lost, missing, row, box in (
                (True, 44, 1.2, 0, "Straight to your friend:  44 ms,  1.2% lost and repaired", "cable instead of Wi-Fi"),
                (True, 44, 9.0, 90, "Straight to your friend:  44 ms,  9% lost", "cable instead of Wi-Fi"),
                (True, 30, 0.0, 0, "Straight to your friend:  30 ms,  0% lost", "as good as this line gets"),
                (False, 178, 0.0, 0, "Through a relay:  178 ms,  0% lost", "Turn on UPnP")):
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"direct": direct, "delay": delay, "lost": lost, "packets": 3600, "missing": missing}, f)
            w.home()
            self.assertTrue(self.shown("LAST CONNECTION", row, "OFFLINE MODE"), row)
            w.choose(4)
            w.press()
            self.assertTrue(self.shown("YOUR LAST CONNECTION", box, f"{delay} ms"))
            w.back()
        for broken in ("", "[]", "{}", '{"direct": true, "delay": "x"}'):
            with open(path, "w", encoding="utf-8") as f:
                f.write(broken)
            w.home()
            self.assertFalse(self.shown("LAST CONNECTION"))

    def test_nothing_is_edited_while_the_game_runs(self):
        w = self.ready()
        self.running = True
        w.look_around()
        w.show("options")
        for row in (0, 1, 3, 5):
            w.choose(row)
            w.press()
            self.assertTrue(self.shown("CLOSE THE GAME FIRST"))
            w.back()
        self.assertTrue(setup.installed(self.game))

    def test_uninstall_asks_first(self):
        for keep in True, False:
            self.install()
            w = self.open()
            w.show("options")
            w.choose(5)
            w.press()
            w.press()                                         # BACK is the chosen one
            self.assertTrue(setup.installed(self.game))
            w.press()
            if not keep:
                self.button(0)                                # untick
            self.button(2)
            self.until(lambda: not w.busy)
            self.assertFalse(setup.installed(self.game), self.shown())
            self.assertEqual(os.path.exists(self.profile), keep)
            self.assertTrue(self.shown("THE MOD IS REMOVED"))
            w.close()

    def test_arrow_keys_stay_in_the_row(self):
        w = self.ready()
        w.show("options")
        w.choose(5)
        w.press()                                             # a tick box above two buttons
        path = []
        for step in (1, 0), (-1, 0), (0, -1), (0, 1):
            w.move(*step)
            path.append(w.at)
        self.assertEqual(path[:3], [2, 1, 0])
        self.assertIn(path[3], (1, 2))

    def test_offers_an_update(self):
        self.install()
        self.write(self.program, b"MZ a newer one")
        w = self.open()
        self.assertTrue(self.shown("UPDATE THE MOD?"))
        w.press()
        self.until(lambda: not w.busy)
        self.assertTrue(self.shown("UPDATED"))
        with open(os.path.join(self.folder, "pes19-online", "PES19-Online.exe"), "rb") as f:
            self.assertEqual(f.read(), b"MZ a newer one")


class NewVersions(Driven):
    def setUp(self):
        super().setUp()
        self.latest.side_effect, self.latest.return_value = None, update.Release("99.0.0", 1, "")
        self.install()
        watch = mock.patch.object(window, "Watch")                                     # no friend network here
        watch.start().return_value.rows = []
        self.addCleanup(watch.stop)

    def test_tells_and_hands_over(self):
        w, started = self.open(watch=True), []
        self.until(lambda: self.shown("A NEW VERSION IS OUT", "99.0.0", VERSION))
        with mock.patch.object(update.Updater, "load", lambda loader: True), mock.patch.object(window.subprocess, "Popen", lambda *a, **k: started.append(a[0])):
            self.button(0)
            self.assertTrue(self.shown("LOADING THE UPDATE"))
            self.until(lambda: started)
        self.assertEqual(started, [[w.updater.path, "--setup-update", self.game]])
        self.assertFalse(self.alive())
        os.rmdir(w.updater.folder)

    def test_no_connection(self):
        w = self.open(watch=True)
        self.until(lambda: self.shown("A NEW VERSION IS OUT"))
        with mock.patch.object(update.Updater, "load", side_effect=OSError("10060")):
            self.button(0)
            self.until(lambda: self.shown("THAT DID NOT WORK", "Is this PC online?"))
        self.assertEqual((w.page, w.busy), ("home", False))
        os.rmdir(w.updater.folder)

    def test_the_one_that_was_loaded_puts_itself_in(self):
        self.write(self.program, b"MZ newer")
        self.window = w = window.Window(self.game, self.program, False, update_now=True)
        self.until(lambda: self.shown("UPDATED"))
        with open(os.path.join(self.folder, setup.FOLDER, setup.PROGRAM), "rb") as f:
            self.assertEqual(f.read(), b"MZ newer")
        w.close()

    def test_an_old_setup_program_is_no_update(self):
        self.write(self.program, b"MZ older")
        with mock.patch.object(windows, "file_version", lambda path: (0, 4, 0) if path == self.program else (0, 5, 0)):
            self.open()
        self.assertFalse(self.window.layers)

    def test_check_by_hand(self):
        w = self.open()
        w.show("options")
        self.assertTrue(self.shown("CHECK FOR UPDATES", f"You have version {VERSION}"))
        for answer, told in ((update.Release(VERSION, 1, ""), "YOU HAVE THE NEWEST VERSION"), (update.Release("99.0.0", 1, ""), "A NEW VERSION IS OUT"),
                             (OSError("no internet"), "THAT DID NOT WORK")):
            self.latest.side_effect = [answer]
            w.choose(2)
            w.press()
            self.assertTrue(self.shown("LOOKING FOR UPDATES"))
            self.until(lambda: self.shown(told))
            self.assertEqual((w.page, w.busy), ("options", False))
            w.back()
        self.assertFalse(w.layers)
        self.running = True                                   # also while the game is open
        self.latest.side_effect = [update.Release("99.0.0", 1, "")]
        w.look_around()
        w.choose(2)
        w.press()
        self.until(lambda: self.shown("It is installed by itself after you close the game."))

    def test_shows_the_version_in_the_game(self):
        with mock.patch.object(windows, "file_version", lambda path: (0, 9, 1) if path.endswith(setup.PROGRAM) else ()):
            self.open()
            self.assertTrue(self.shown("INSTALLED  0.9.1"))

    def test_an_old_file_opens_the_newer_program_in_the_game(self):
        there, started = os.path.join(self.folder, setup.FOLDER, setup.PROGRAM), []
        versions = {there: (0, 9, 1)}
        with mock.patch.object(windows, "FROZEN", True), mock.patch.object(windows, "file_version", lambda path: versions.get(path, (0, 4, 1))), \
                mock.patch.object(window.subprocess, "Popen", lambda *a, **k: started.append(a[0])), mock.patch.object(window, "Window") as opened:
            window.main(self.game)
            self.assertEqual((started, opened.called), ([[there]], False))
            versions[there] = (0, 4, 1)
            window.main(self.game)
            self.assertEqual((len(started), opened.called), (1, True))

    def test_can_be_switched_off(self):
        w = self.open()
        w.show("options")
        self.assertTrue(self.shown("AUTOMATIC UPDATES", "ON: "))
        w.choose(1)
        w.press()
        self.assertTrue(self.shown("AUTOMATIC UPDATES", "OFF"))
        self.assertFalse(setup.friends_of(self.game).updates)
        self.running = True
        w.look_around()
        w.choose(1)
        w.press()
        self.assertTrue(self.shown("CLOSE THE GAME FIRST"))
        self.assertFalse(setup.friends_of(self.game).updates)


class Online(Driven):
    def test_shows_who_is_online(self):
        test = self

        class Line:
            def __init__(self, old):
                self.asked, self.version = None, {} if old else {"rules": RULES}

            def send(self, message):
                self.asked = message

            async def receive(self):
                test.assertEqual(self.asked["msgid"], "STATUS")
                return {"msgid": "STATUS", "result": "NOERR", "name": "Karim" if self.version else "Omar",
                        "state": presence.HOSTING, **self.version}

            def close(self):
                pass

        class Node:
            stopped = False

            def __init__(self, key, welcome):
                self.address = my_address(key)

            async def start(self):
                pass

            async def dial(self, address, timeout=0):
                if address == b"z" * 32:
                    raise ConnectionError("away")
                return Line(old=address == b"o" * 32)

            async def stop(self):
                Node.stopped = True
        self.install()
        friends = setup.friends_of(self.game)
        friends.add(b"k" * 32, b"s" * 10)
        friends.add(b"o" * 32, b"s" * 10)
        friends.add(b"z" * 32, b"s" * 10)
        with mock.patch.object(net, "Node", Node):
            w = self.open(watch=True)
            w.show("friends")
            self.until(lambda: self.shown("Karim", "HOSTING  -", "Omar", "THEY NEED THE UPDATE", "OFFLINE", "2 ONLINE"))
            self.running = True                               # the game's own helper takes over
            w.look_around()
            self.assertTrue(Node.stopped)
            self.assertIsNone(w.watch)


class Address(unittest.TestCase):
    def test_our_code_names_our_place_on_the_network(self):
        async def real(key):
            node = net.Node(key, None)
            await node.start()
            try:
                return node.address
            finally:
                await node.stop()
        key = os.urandom(32)
        self.assertEqual(asyncio.run(real(key)), my_address(key))


if __name__ == "__main__":
    unittest.main()
