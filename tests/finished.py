"""Install, run and uninstall the finished setup program in a folder that only looks like the game's:

    python tests/finished.py dist/PES19-Online-Setup.exe
"""
import os
import struct
import subprocess
import sys
import tempfile
import time

GAME = "PES2019-stand-in.exe"
IDLE = [sys.executable, "-c", "import time; time.sleep(120)"]


def files(folder):
    found = {}
    for place, _, names in os.walk(folder):
        for name in names:
            with open(os.path.join(place, name), "rb") as f:
                found[os.path.relpath(os.path.join(place, name), folder)] = f.read()
    return found


def main(program):
    program = os.path.abspath(program)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        folder = os.path.join(tmp, "PES 2019")
        game, home = os.path.join(folder, GAME), os.path.join(folder, "pes19-online")
        os.makedirs(folder)
        with open(game, "wb") as f:                       # the start of a program made when version 1.02.00 was
            f.write(b"MZ".ljust(0x3C, b"\0") + struct.pack("<I", 0x80) + bytes(0x40) + b"PE\0\0" + bytes(4) + struct.pack("<I", 0x5BAD5408))
        env = {**os.environ, "PES19_GAME_EXE": GAME, "PES19_PROFILE": os.path.join(tmp, "profile"),
               "LOCALAPPDATA": os.path.join(tmp, "local"), "PES19_DOCUMENTS": os.path.join(tmp, "documents")}

        def run(*args):
            assert subprocess.run([program, *args], env=env, timeout=120).returncode == 0, args

        before = files(folder)
        run("--install", game, "Alex")
        after = files(folder)
        assert set(after) - set(before) == {"winhttp.dll", os.path.join("pes19-online", "PES19-Online.exe")}, set(after)
        assert b"PES19-Online-%lu" in after["winhttp.dll"]
        with open(program, "rb") as f:
            assert after[os.path.join("pes19-online", "PES19-Online.exe")] == f.read()
        print("installed")

        playing = subprocess.Popen(IDLE)                  # the helper lives as long as the game
        helper = subprocess.Popen([os.path.join(home, "PES19-Online.exe"), "--helper", str(playing.pid)], env=env)
        log, text, end = os.path.join(home, "data", "helper.log"), "", time.monotonic() + 60
        while "ready" not in text and helper.poll() is None and time.monotonic() < end:
            time.sleep(0.5)
            if os.path.exists(log):
                with open(log, encoding="utf-8") as f:
                    text = f.read()
        playing.kill()
        print(text)
        assert "ready" in text, "the helper did not start"
        assert helper.wait(30) == 0
        print("helper started, and ended with the game")

        run("--uninstall", game)
        assert files(folder) == before, set(files(folder))
        print("uninstalled: the folder is as it was")


if __name__ == "__main__":
    main(sys.argv[1])
