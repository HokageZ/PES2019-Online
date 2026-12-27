"""Install, run, update and uninstall the finished setup program in a folder that only looks like the game's:

    python tests/finished.py dist/PES19-Online-Setup.exe
"""
import functools
import http.server
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pes19 import VERSION, update, windows

GAME = "PES2019-stand-in.exe"
IDLE = [sys.executable, "-c", "import time; time.sleep(120)"]


def files(folder):
    found = {}
    for place, _, names in os.walk(folder):
        for name in names:
            with open(os.path.join(place, name), "rb") as f:
                found[os.path.relpath(os.path.join(place, name), folder)] = f.read()
    return found


def publish(program, folder):
    """A page with a release 99.0.0: this program with another number in its properties. Returns its address and content."""
    with open(program, "rb") as f:
        data = bytearray(f.read())
    at = data.index(struct.pack("<I", 0xFEEF04BD)) + 8
    data[at:at + 8] = struct.pack("<II", 99 << 16, 0)
    for place, name in (("download/v99.0.0", update.PROGRAM), ("latest/download", update.DETAILS)):
        os.makedirs(os.path.join(folder, place))
    newer = os.path.join(folder, "download/v99.0.0", update.PROGRAM)
    with open(newer, "wb") as f:
        f.write(data)
    assert windows.file_version(newer) == (99, 0, 0)
    with open(os.path.join(folder, "latest/download", update.DETAILS), "w") as f:
        f.write(update.describe(newer, "99.0.0"))
    page = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=folder))
    threading.Thread(target=page.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{page.server_port}/", bytes(data)


def main(program):
    program = os.path.abspath(program)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        folder = os.path.join(tmp, "PES 2019")
        game, home = os.path.join(folder, GAME), os.path.join(folder, "pes19-online")
        os.makedirs(folder)
        with open(game, "wb") as f:                       # the start of a program made when version 1.02.00 was
            f.write(b"MZ".ljust(0x3C, b"\0") + struct.pack("<I", 0x80) + bytes(0x40) + b"PE\0\0" + bytes(4) + struct.pack("<I", 0x5BAD5408))
        page, newer = publish(program, os.path.join(tmp, "page"))
        assert windows.file_version(program) == update.numbers(VERSION)
        env = {**os.environ, "PES19_GAME_EXE": GAME, "PES19_PROFILE": os.path.join(tmp, "profile"),
               "PES19_UPDATE_PAGE": page, "LOCALAPPDATA": os.path.join(tmp, "local"), "PES19_DOCUMENTS": os.path.join(tmp, "documents")}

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

        log = os.path.join(home, "data", "helper.log")
        playing = subprocess.Popen(IDLE)                  # in offline mode: nothing for friends, and it still ends with the game
        helper = subprocess.Popen([os.path.join(home, "PES19-Online.exe"), "--helper", str(playing.pid), "offline"], env=env)
        end = time.monotonic() + 60
        while time.monotonic() < end and not (os.path.exists(log) and b"offline mode" in open(log, "rb").read()):
            time.sleep(0.2)
        playing.kill()
        assert helper.wait(30) == 0
        with open(log, encoding="utf-8") as f:
            text = f.read()
        assert "offline mode" in text and "INFO    ready" not in text, text
        print("helper ran in offline mode")

        playing = subprocess.Popen(IDLE)                  # the helper lives as long as the game
        helper = subprocess.Popen([os.path.join(home, "PES19-Online.exe"), "--helper", str(playing.pid)], env=env)
        text, end = "", time.monotonic() + 60
        while "is ready" not in text and helper.poll() is None and time.monotonic() < end:
            time.sleep(0.5)
            if os.path.exists(log):
                with open(log, encoding="utf-8") as f:
                    text = f.read()
        playing.kill()
        print(text)
        assert "INFO    ready" in text, "the helper did not start"
        assert "version 99.0.0 is ready" in text, "the helper did not find the update"
        assert helper.wait(30) == 0
        print("helper started, loaded an update, and ended with the game")

        def updated():
            with open(os.path.join(home, "PES19-Online.exe"), "rb") as f:
                return f.read() == newer
        end = time.monotonic() + 60
        while not updated() and time.monotonic() < end:
            time.sleep(0.5)
        assert updated(), "the update was not installed"
        run("--update", game)                             # an older one does not go back
        assert updated()
        print("the update is in place")

        run("--uninstall", game)
        assert files(folder) == before, set(files(folder))
        print("uninstalled: the folder is as it was")


if __name__ == "__main__":
    main(sys.argv[1])
