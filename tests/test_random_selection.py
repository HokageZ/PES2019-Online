"""Random selection in the add-on, with a stand-in for the game: random_selection.cpp."""
import os
import subprocess
import tempfile
import unittest

from tests.test_controls import ADDON, build

HERE = os.path.dirname(os.path.abspath(__file__))
ROOM, QUICK, DRAW = "Online/Lobby/LobbyProcessTeamDataSync", "Online/Quick/QuickProcessTeamDataSync", "Online/RandomSelection/OnRsProcLottery"
WITHOUT = "random selection: this match goes without"


class Random(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.path.exists(build.VSWHERE):
            raise unittest.SkipTest("no C++ compiler here")
        cls.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(cls.folder.cleanup)
        build.OUT = cls.folder.name
        build.run(f'cl /nologo /std:c++17 /utf-8 /EHsc /O2 /MT /W3 /WX /wd4505 /DUNICODE /D_UNICODE /I"{ADDON}" "{HERE}\\random_selection.cpp" '
                  '/Fe:random.exe /link d3d11.lib dxgi.lib d2d1.lib dwrite.lib ole32.lib windowscodecs.lib user32.lib')

    def play(self, *words):
        done = subprocess.run([os.path.join(self.folder.name, "random.exe"), *words], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout.splitlines()

    def squads(self, line):
        players, goalkeepers, squads = line.split(", ")
        return int(players.split()[0]), int(goalkeepers.split()[0]), {int(s): int(n) for s, n in (x.split(":") for x in squads.split()[1:])}

    def test_nothing_changes_without_it(self):
        self.assertEqual(self.play("off", ROOM, QUICK, "Online/Lobby/LobbyMatchMenu", "draw"),
                         [f"{ROOM} | {ROOM}", f"{QUICK} | {QUICK}", "Online/Lobby/LobbyMatchMenu | Online/Lobby/LobbyMatchMenu", "stage 5, draws 0"])

    def test_the_way_there_and_back(self):
        for side, stage in ((0, "stage 1, draws 1"), (1, "stage 5, draws 0")):           # one of the two draws, always the same one
            told, there, drew, within, over, back, players, trades, again = self.play(
                f"side={side}", "on", ROOM, "draw", "Online/RandomSelection/OnRsMenuLotsPre", QUICK, "list", QUICK)
            self.assertIn(f"players to draw from, we are side {side}", told)
            self.assertEqual((there, drew, back), (f"{DRAW} | {DRAW}", stage, f"{ROOM} | {ROOM}"))
            self.assertEqual((within, over), ("Online/RandomSelection/OnRsMenuLotsPre | Online/RandomSelection/OnRsMenuLotsPre",
                                              "random selection: the squads are drawn"))
            self.assertEqual((self.squads(players)[0], trades), (int(told.split()[2]), "trades 0"))
            self.assertEqual(again, f"{QUICK} | {QUICK}")

    def test_switched_off_on_the_way_still_leads_back(self):
        self.assertEqual(self.play("on", ROOM, "off", QUICK)[-1], f"{ROOM} | {ROOM}")

    def test_the_second_match_draws_again(self):
        lines = self.play("on", ROOM, "draw", QUICK, ROOM, "draw", QUICK)
        self.assertEqual([lines.count(x) for x in (f"{DRAW} | {DRAW}", "stage 1, draws 1", f"{ROOM} | {ROOM}")], [2, 2, 2])

    def test_when_it_can_not_be(self):
        for why in ("side=2", "alone", "career", "few"):
            self.assertEqual(self.play(why, "on", ROOM), [WITHOUT, f"{ROOM} | {ROOM}"], why)

    def test_four_strong_squads(self):
        seen = set()
        for line in self.play(*(f"pick={n}" for n in range(200))):
            players, goalkeepers, squads = self.squads(line)
            self.assertGreaterEqual(players, 64)
            self.assertGreaterEqual(goalkeepers, 6)
            self.assertLess(max(squads), 48)                                             # none of the weak ones
            self.assertTrue(all(n <= 25 for n in squads.values()))                       # nobody twice
            seen |= squads.keys()
        self.assertGreater(len(seen), 40)


if __name__ == "__main__":
    unittest.main()
