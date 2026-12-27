"""The setup window, driven with the keyboard's own functions. It is never shown."""
import asyncio
import gc
import os
import time
import unittest
from unittest import mock

from pes19 import RULES, net, presence, setup, window, windows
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
        for target, name, value in ((windows, "Clipboard", lambda: self.clipboard), (windows, "search_game", lambda: ""),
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
        self.assertEqual((w.page, len(w.items), w.layers), ("home", 3, []))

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
        w.move(0, 1)
        w.press()
        w.press()                                             # BACK is the chosen one
        self.assertEqual(w.code(), before)
        w.press()
        self.button(1)
        self.assertNotEqual(w.code(), before)
        self.assertEqual(self.clipboard.text, w.code())

    def test_nothing_is_edited_while_the_game_runs(self):
        w = self.ready()
        self.running = True
        w.look_around()
        w.show("options")
        for row in (0, 1, 3):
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
            w.choose(3)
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
        w.choose(3)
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
