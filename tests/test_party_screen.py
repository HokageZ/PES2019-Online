"""The party screen in the add-on, with a stand-in for the game: party_screen.cpp."""
import os
import re
import subprocess
import tempfile
import unittest

from tests.test_controls import ADDON, build

HERE = os.path.dirname(os.path.abspath(__file__))
ROOM = """room\tSam's room\t1 V 1 MATCH\t2 OF 4
player\tSam\tNOT READY\tamber\t\thost me
player\tأحمد\tREADY\tgreen\t84 MS\t
rule\tTIME\t10 MINUTES
friend\t7\tNina\tONLINE\tgreen\tOK: invite
friend\t3\tKim\tOFFLINE\tgrey\t
"""
RANDOM = "random\toff\tyours\tEveryone gets drawn players\n"
NEWS = "news\t1\tNINA INVITES YOU\tChoose Online, then Join.\n"
GAME, BLUE, GREEN, PAPER, NAVY = "008000", "0d76ec", "2ecc71", "f1f3f4", "153a66"


class Screen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.path.exists(build.VSWHERE):
            raise unittest.SkipTest("no C++ compiler here")
        cls.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(cls.folder.cleanup)
        build.OUT = cls.folder.name
        build.run(f'cl /nologo /std:c++17 /utf-8 /EHsc /O2 /MT /W3 /WX /wd4505 /DUNICODE /D_UNICODE /I"{ADDON}" "{HERE}\\party_screen.cpp" '
                  '/Fe:screen.exe /link d3d11.lib dxgi.lib d2d1.lib dwrite.lib ole32.lib windowscodecs.lib user32.lib delayimp.lib /DELAYLOAD:d3d11.dll /DELAYLOAD:d2d1.dll')

    def file(self, name, text):
        path = os.path.join(self.folder.name, name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return path

    def play(self, *words, size=(1280, 720), plain="none"):
        """What is to be seen at each "look"."""
        done = subprocess.run([os.path.join(self.folder.name, "screen.exe"), *map(str, size), os.path.join(self.folder.name, plain), *words],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        looks = [line for line in done.stdout.splitlines() if line.startswith("menu ")]
        return [dict(re.findall(r"(\w+) ([\w: ]*?)(?=,| row|$)", look.replace("orders", "orders ").replace("  ", " "))) for look in looks]

    def test_it_stands_in_for_the_room_only(self):
        text = "text=" + self.file("room.txt", ROOM)
        before, inside, dialog, again, left = self.play("wait", "look", text, "shown", "look", "covered", "wait", "look", "free", "wait", "look",
                                                        "out", "wait", "look")
        self.assertEqual([s["button"] for s in (before, inside, dialog, again, left)], [GAME, BLUE, GAME, BLUE, GAME])
        self.assertEqual(inside["friend"], PAPER)

    def test_the_games_menu_stays_at_work(self):
        text = "text=" + self.file("room.txt", ROOM)
        down, pressed = self.play(text, "shown", "down", "down", "look", "ok", "look")
        self.assertEqual((down["menu"], down["moves"], down["button"]), ("3", "2", GREEN))       # READY is not the chosen one any more
        self.assertEqual((pressed["presses"], pressed["orders"].strip()), ("1", ""))

    def test_the_friends_column_is_ours(self):
        text = "text=" + self.file("random.txt", ROOM + RANDOM)
        over, asked, back = self.play(text, "shown", "right", "look", "ok", "down", "ok", "down", "ok", "look", "left", "down", "look")
        self.assertEqual((over["friends"], over["menu"], over["moves"]), ("1", "1", "0"))
        self.assertEqual((asked["orders"].split(), asked["presses"], asked["moves"]), (["2:1", "1:7"], "0", "0"))   # nothing for Kim, who is away
        self.assertEqual((back["friends"], back["menu"], back["moves"]), ("0", "2", "1"))

    def test_without_our_picture_the_keys_are_the_games(self):
        self.file("chosen", "")
        look, = self.play("text=" + self.file("random.txt", ROOM + RANDOM), "wait", "right", "ok", "look", plain="chosen")
        self.assertEqual((look["button"], look["friends"], look["presses"], look["orders"].strip()), (GAME, "0", "1", ""))

    def test_a_card_on_any_screen(self):
        text = "text=" + self.file("news.txt", NEWS)
        look, = self.play("out", "wait", text, "shown", "look")
        self.assertEqual((look["card"], look["button"]), (NAVY, GAME))

    def test_other_shapes_of_screen(self):
        text = "text=" + self.file("room.txt", ROOM)
        for size in ((1024, 768), (2560, 1080), (800, 600)):
            look, = self.play(text, "shown", "look", size=size)
            self.assertEqual((look["button"], look["friend"]), (BLUE, PAPER), size)


if __name__ == "__main__":
    unittest.main()
