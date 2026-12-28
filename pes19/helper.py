"""Runs beside the game and ends with it. The add-on in the game starts it (addon.cpp).

This PC's own server for the game, the pages and connection test the game needs before
it goes online, and the line to friends. Everything the player sees is in the game.

In offline mode, which is switched on in the setup program, there is no server and no line
to friends. Then it only waits for the end of the game, for the edited players and updates.

Online matches need the players the game shipped with. A game that was started with
edited players offers to start again without them; they are back when it closes (edits.py).
"""
import asyncio
import hashlib
import json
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
from .party import Board, Party
from .server import Server
from .presence import PLAYING
from .stock import StockRule
from .stun import Stun
from .tunnel import ME
from .setup import AT_WORK, LINE, UPDATES
from .update import Updater

log = logging.getLogger("pes19")
CHALLENGE = hashlib.sha256(b"PES19 friends").digest()[:16]     # the same everywhere, so that PCs can compare
HERE = os.environ.get("PES19_HERE", "127.0.0.1")               # tests put a second PC on another one
LOADING = 600                     # seconds an update may still load after the game was closed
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
        self.pid, self.board = pid, Board(pid)
        self._shared = mmap.mmap(-1, 64, tagname=f"PES19-Online-{pid}")      # menu.h writes the pressed card here

    def choice(self):
        return struct.unpack_from("<i", self._shared)[0]

    def join_team(self, team):
        """Which kind of lobby the Join card leads to from now on."""
        struct.pack_into("<i", self._shared, 4, team)


def note_line(folder, told):
    """For the setup program's first page."""
    path = os.path.join(folder, LINE)
    try:
        with open(path + ".new", "w", encoding="utf-8") as f:
            json.dump(told, f)
        os.replace(path + ".new", path)
    except OSError as error:
        log.info("line: %s", error)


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


async def care_for(server, updater, wifi):
    """During a match nothing else may use the line: no update, no search for other Wi-Fi networks."""
    before = False
    while True:
        playing = server.about()["state"] == PLAYING
        if updater:
            updater.paused = playing
        if playing != before:
            before = playing
            try:
                if not playing:
                    wifi.usual()
                elif told := wifi.calm():
                    log.info("Wi-Fi: no search for other networks during the match (%d)", told)
            except (OSError, AttributeError) as error:         # a Windows without Wi-Fi
                log.info("Wi-Fi: %s", error)
        await asyncio.sleep(1)


async def serve(friends_path, ended, game=None, clean=lambda: True, restart=None, node=Node, clipboard=windows.Clipboard, updater=None,
                wifi=None, folder=""):
    """Until the event `ended`, which comes when the game closes."""
    friends = open_friends(friends_path)
    # The game only insists on the ports of the gate and the connection test; it is told all others.
    server = Server({"listen": HERE, "public_address": HERE, "allow_local": True, "account_port": 0, "menu_port": 0},
                    StockRule(CHALLENGE), None, friends, None, clipboard(), clean)
    server.restart, server.updater = restart, updater
    if folder:
        server.on_line = lambda told: note_line(folder, told)
    if game:
        server.choice, server.join_team = game.choice, game.join_team
    server.node = node(friends.key, server.welcome)
    await server.node.start()
    stun = Stun(hosts=(HERE, also(HERE)), report=ME)
    pages = watch = cares = shows = None
    wifi = wifi or windows.Wifi()
    try:
        pages = await start_pages(0)
        server.pages_port = pages.sockets[0].getsockname()[1]
        await patiently(stun.start)
        await patiently(server.start)
        log.info("ready")
        watch = asyncio.create_task(server.presence.run(lambda: not server.online() or server.about()["state"] == PLAYING))
        cares = asyncio.create_task(care_for(server, updater, wifi))
        if game:
            shows = asyncio.create_task(Party(server, game.board).run())
        await ended.wait()
    finally:
        if cares:
            cares.cancel()
            wifi.usual()
            if updater:
                updater.paused = False
        stun.stop()
        for task in (watch, shows):
            if task:
                task.cancel()
        if pages:
            pages.close()
        try:
            async with asyncio.timeout(5):
                await server.stop()
                await server.node.stop()
        except TimeoutError:
            log.info("did not close in time")


class Helper:
    def __init__(self, program, pid, edits=None, system=windows, updater=None, offline=False):
        self.program, self.pid, self.system, self.updater, self.offline = program, pid, system, updater, offline
        self.game = os.path.join(os.path.dirname(os.path.dirname(program)), windows.GAME_EXE)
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
        if self.updater:
            self.updater.start()
        try:
            if self.offline:
                log.info("offline mode")
                return await ended.wait()
            await serve(friends_path, ended, clean=lambda: not self.edits.loaded(), restart=self.restart, updater=self.updater, **parts)
        finally:
            await waiting                                      # also when we failed: the edited players may be away
            log.info("the game closed")
            await asyncio.to_thread(self._after)

    def _after(self):
        end = time.monotonic() + 20                            # another copy of the game may take a moment to go
        while self.system.game_running() and time.monotonic() < end:
            time.sleep(0.2)
        if not self.restarting:
            if not self.edits.disconnect():
                self._update()
            return
        if self.edits.settle() == "restart" or self.edits.loaded():
            log.warning("the edited players could not be put aside; nothing changed")
            self.edits.disconnect()
            return
        self.system.start_game(self.game)
        time.sleep(HANDOVER)
        self.edits.disconnect()                                # the new helper keeps them away now; if none came, they return


    def _update(self):
        """The game is closed and the edited players are back: a new version may take our place."""
        if not self.updater:
            return
        end = time.monotonic() + LOADING
        needed = lambda: self.system.game_running() or windows.signalled(AT_WORK)      # the next game, or the setup program
        while self.updater.loading and time.monotonic() < end and not needed():
            time.sleep(0.2)
        self.updater.stop()
        if self.updater.ready and not needed() and self.updater.install(self.game):
            log.info("version %s takes over", self.updater.release.version)


def updates(program, folder, friends_path):
    """Only where the player wants them, and where we may write into the game's folder without asking Windows."""
    beside = os.path.normcase(os.path.dirname(folder)) == os.path.normcase(os.path.dirname(program))
    return Updater(os.path.join(folder, UPDATES)) if windows.FROZEN and beside and open_friends(friends_path).updates else None


def main(program, pid, offline=False):
    folder = data_folder(program)
    handler = logging.handlers.RotatingFileHandler(os.path.join(folder, "helper.log"), maxBytes=1 << 20, backupCount=1,
                                                   encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", handlers=[handler])
    log.info("helper for game %d", pid)
    try:
        friends = friends_file(folder)
        if not offline and not windows.be_quick():
            log.info("Windows did not give the helper a higher priority")
        asyncio.run(Helper(program, pid, updater=updates(program, folder, friends), offline=offline).run(friends, game=Game(pid), folder=folder),
                    loop_factory=windows.Loop)
        return 0
    except Exception:
        log.exception("the helper stopped")
        return 1
