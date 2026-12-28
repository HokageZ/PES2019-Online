"""What a player presses while an online match waits: addon/controls.h, built into a small program and run."""
import importlib.util
import os
import subprocess
import tempfile
import unittest

ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "addon")
spec = importlib.util.spec_from_file_location("addon_build", os.path.join(ADDON, "build.py"))
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)

# Each word is one look at the controller: "-" while the match waits, "+" for a step it plays, then the button
# and where the stick points. A number lets that many milliseconds pass. It prints what the steps used.
PROGRAM = r"""
#include <windows.h>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <utility>
#include "menu.h"
#include "controls.h"
int main(int count, char** words) {
    double time = 0;
    Missed missed;
    int presses = 0;
    for (int i = 1; i < count; i++) {
        const char* w = words[i];
        if (*w != '-' && *w != '+') { time += atof(w); continue; }
        PadState now = {w[1] == '.' ? 0ul : static_cast<DWORD>(w[1]), {static_cast<float>(w[2]), 1, 0, 0}};
        if (*w == '-') { presses += missed.see(now, time); continue; }
        missed.next(now, time);
        printf("%c%c ", now.buttons ? static_cast<char>(now.buttons) : '.', static_cast<char>(now.sticks[0]));
    }
    printf("%d", presses);
}
"""


class Waiting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.path.exists(build.VSWHERE):
            raise unittest.SkipTest("no C++ compiler here")
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        build.OUT = cls.folder.name
        build.write("check.cpp", PROGRAM)
        build.run(f'cl /nologo /std:c++17 /utf-8 /EHsc /O2 /MT /W3 /WX /wd4505 /I"{ADDON}" check.cpp /Fe:check.exe')
        cls.program = os.path.join(cls.folder.name, "check.exe")

    def play(self, looks):
        *steps, presses = subprocess.run([self.program, *looks.split()], capture_output=True, text=True, check=True).stdout.split()
        return " ".join(steps), int(presses)

    def test_nothing_changes_while_the_match_runs(self):
        self.assertEqual(self.play("+.r 17 +Pr 17 +Pu 17 +.u 17 +Su"), (".r Pr Pu .u Su", 0))

    def test_a_press_that_goes_on_is_not_late(self):
        self.assertEqual(self.play("+.r 17 -.r 17 -Pr 17 +Pr 17 +Pu 17 +.u"), (".r Pr Pu .u", 1))

    def test_a_short_press_arrives_with_its_direction_and_length(self):
        steps, presses = self.play("+.r 17 -Pr 50 -.u 17 +.u 17 +.u 17 +.u 17 +.u")
        self.assertEqual((steps, presses), (".r Pr Pr Pr .u", 1))

    def test_two_presses_keep_their_order(self):
        steps, presses = self.play("+.r 17 -Cr 17 -.r 17 -Pu 17 -.d 17 +.d 17 +.d 17 +.d 17 +.d 17 +.d")
        self.assertEqual((steps, presses), (".r Cr .r Pu .d .d", 2))

    def test_what_is_pressed_meanwhile_comes_after(self):
        steps, _ = self.play("+.r 17 -Pr 34 -.r 17 +Sr 17 +Sr 17 +Sr 17 +Sr 17 +.r 17 +.r")
        self.assertEqual(steps, ".r Pr Pr .r Sr .r .r")

    def test_letting_go_and_pressing_again_is_two_presses(self):
        self.assertEqual(self.play("+Pr 17 -.r 17 -Pr 17 +Pr 17 +Pr"), ("Pr .r Pr", 1))

    def test_a_long_hold_does_not_make_everything_late(self):
        steps, _ = self.play("+.r 17 -Sr 400 -.r 17" + " +.r 17" * 8)
        self.assertEqual(steps, ".r" + " Sr" * 6 + " .r .r")

    def test_wild_pressing_does_not_pile_up(self):
        looks = "+.r 17" + " -Pr 17 -.r 17" * 12 + " +.r 17" * 30
        steps, _ = self.play(looks)
        self.assertEqual(steps.split()[-8:], [".r"] * 8)

    def test_presses_in_a_break_are_forgotten(self):
        steps, _ = self.play("+.r 17 -Pr 50 -.r 700 -Sr 50 -.r 17 +.r 17 +.r")
        self.assertEqual(steps, ".r .r .r")


if __name__ == "__main__":
    unittest.main()
