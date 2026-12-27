"""Runs beside the game and ends with it. The add-on in the game starts it (addon.cpp).

This PC's own server for the game, the pages and connection test the game needs before
it goes online, and the line to friends. Everything the player sees is in the game.

Online matches need the players the game shipped with. A game that was started with
edited players offers to start again without them; they are back when it closes (edits.py).
"""
import asyncio
import hashlib
import logging
import logging.handlers
import mmap
import os
import struct
import time

from . import windows
from .edits import Edits
from .friends import friends_file, open_friends
from .local import start_pages
from .net import Node
from .server import Server
from .presence import PLAYING
from .stock import StockRule
from .stun import Stun
from .tunnel import ME

log = logging.getLogger("pes19")
CHALLENGE = hashlib.sha256(b"PES19 friends").digest()[:16]     # the same everywhere, so that PCs can compare
HERE = os.environ.get("PES19_HERE", "127.0.0.1")               # tests put a second PC on another one
HANDOVER = 40                     # seconds the old helper stays until the one of the new game has taken over


def also(host):
    """The address after this one: the connection test needs two."""
    first, _, last = host.rpartition(".")
    return f"{first}.{int(last) + 1}"


def data_folder(program):
    """Beside the program, or in the user's own folder where Windows does not let us write there."""
    beside = os.path.join(os.path.dirname(program), "data")
    try:
        os.makedirs(beside, exist_ok=True)
        with open(os.path.join(beside, "helper.log"), "a", encoding="utf-8"):
            return beside
    except OSError:
        own = os.path.join(os.environ["LOCALAPPDATA"], "PES19 Online")
        os.makedirs(own, exist_ok=True)
        return own


class Game:
    """The game that started us."""

    def __init__(self, pid):
        self.pid = pid
        self._shared = mmap.mmap(-1, 64, tagname=f"PES19-Online-{pid}")      # menu.h writes the pressed card here

    def choice(self):
        return struct.unpack_from("<i", self._shared)[0]

    def join_team(self, team):
        """Which kind of lobby the Join card leads to from now on."""
        struct.pack_into("<i", self._shared, 4, team)


async def patiently(start, seconds=20):
    """The helper of a game that was closed a moment ago may still hold the ports."""
    end = time.monotonic() + seconds
    while True:
        try:
            return await start()
        except OSError as error:
            if time.monotonic() > end:
                raise
            log.info("waiting: %s", error)
            await asyncio.sleep(0.5)


async def serve(friends_path, ended, game=None, clean=lambda: True, restart=None, node=Node, clipboard=windows.Clipboard):
    """Until the event `ended`, which comes when the game closes."""
    friends = open_friends(friends_path)
    # The game only insists on the ports of the gate and the connection test; it is told all others.
    server = Server({"listen": HERE, "public_address": HERE, "allow_local": True, "account_port": 0, "menu_port": 0},
                    StockRule(CHALLENGE), None, friends, None, clipboard(), clean)
    server.restart = restart
    if game:
        server.choice, server.join_team = game.choice, game.join_team
    server.node = node(friends.key, server.welcome)
    await server.node.start()
    stun = Stun(hosts=(HERE, also(HERE)), report=ME)
    pages = watch = None
    try:
        pages = await start_pages(0)
        server.pages_port = pages.sockets[0].getsockname()[1]
        await patiently(stun.start)
        await patiently(server.start)
        log.info("ready")
        watch = asyncio.create_task(server.presence.run(lambda: not server.online() or server.about()["state"] == PLAYING))
        await ended.wait()
    finally:
        stun.stop()
        if watch:
            watch.cancel()
        if pages:
            pages.close()
        try:
            async with asyncio.timeout(5):
                await server.stop()
                await server.node.stop()
        except TimeoutError:
            log.info("did not close in time")


class Helper:
    def __init__(self, program, pid, edits=None, system=windows):
        self.program, self.pid, self.system = program, pid, system
        self.edits = edits or Edits(program, system)
        self.restarting = False

    def restart(self):
        """The player chose to play online without their edited players."""
        try:
            self.edits.connect()                               # the game still runs, so this only announces it
        except OSError as error:
            log.warning("edited players: %s", error)
            return
        self.restarting = True
        self.system.end_program(self.pid)

    async def run(self, friends_path, **parts):
        if self.edits.stock_session():
            self.edits.connect()                               # started by restart(): keep them away for this game
        else:
            self.edits.settle()                                # after a crash or a power cut they may still be away
        ended, loop = asyncio.Event(), asyncio.get_running_loop()
        waiting = loop.run_in_executor(None, self.system.wait_for_end, self.pid)
        waiting.add_done_callback(lambda _: ended.set())
        try:
            await serve(friends_path, ended, clean=lambda: not self.edits.loaded(), restart=self.restart, **parts)
        finally:
            await waiting                                      # also when we failed: the edited players may be away
            log.info("the game closed")
            await asyncio.to_thread(self._after)

    def _after(self):
        end = time.monotonic() + 20                            # another copy of the game may take a moment to go
        while self.system.game_running() and time.monotonic() < end:
            time.sleep(0.2)
        if not self.restarting:
            self.edits.disconnect()
            return
        if self.edits.settle() == "restart" or self.edits.loaded():
            log.warning("the edited players could not be put aside; nothing changed")
            self.edits.disconnect()
            return
        self.system.start_game(os.path.join(os.path.dirname(os.path.dirname(self.program)), windows.GAME_EXE))
        time.sleep(HANDOVER)
        self.edits.disconnect()                                # the new helper keeps them away now; if none came, they return


def main(program, pid):
    folder = data_folder(program)
    handler = logging.handlers.RotatingFileHandler(os.path.join(folder, "helper.log"), maxBytes=1 << 20, backupCount=1,
                                                   encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", handlers=[handler])
    log.info("helper for game %d", pid)
    try:
        asyncio.run(Helper(program, pid).run(friends_file(folder), game=Game(pid)))
        return 0
    except Exception:
        log.exception("the helper stopped")
        return 1
