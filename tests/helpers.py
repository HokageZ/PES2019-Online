import asyncio
import base64
import hashlib
import json
import logging
import os
import tempfile
import unittest

from pes19.client import GameClient, SimulatedPlayer
from pes19.server import Server
from pes19.stock import StockRule

CHALLENGE = bytes(range(16))
STOCK = {"player_sum": "29BDA03D0593FBE2298015AB9FBEAD21", "entry_sum": "00112233445566778899AABBCCDDEEFF"}
EDITED = "29BDA03E0593FBE2298015AB9FBEAD21"        # one stat raised by one


def digest(checksum, challenge=CHALLENGE):
    """What the game computes; written separately from the pes19 package on purpose."""
    return hashlib.md5(challenge + base64.b64decode(checksum)[0:16]).digest()


APPROVED = {"label": "test", "player_hash": digest(STOCK["player_sum"]).hex(),
            "entry_hash": digest(STOCK["entry_sum"]).hex()}


async def settle():
    """Let queued pushes travel over loopback."""
    await asyncio.sleep(0.03)


class ServerCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)     # debug mode makes these tests 5x slower
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.server = await self.boot()

    async def boot(self, stock=(APPROVED,), **config):
        base = {"gate_port": 0, "account_port": 0, "menu_port": 0, "allowed_users": ["ana", "ben", "cem", "dan", "eve"]}
        server = Server({**base, **config}, StockRule(CHALLENGE, stock), self.tmp.name)
        await server.start()
        self.addAsyncCleanup(server.stop)
        return server

    async def client(self, role="menu", server=None, encrypted=True):
        client = await GameClient(encrypted, role.upper()).connect("127.0.0.1", (server or self.server).ports[role])
        self.addAsyncCleanup(client.close)
        return client

    async def player(self, name, player_sum=STOCK["player_sum"], entry_sum=STOCK["entry_sum"], server=None, **kw):
        player = SimulatedPlayer(name, player_sum, entry_sum, **kw)
        player.result = await player.go_online("127.0.0.1", (server or self.server).ports["gate"])
        if player.menu:
            self.addAsyncCleanup(player.menu.close)
        return player

    def log_text(self):
        with open(os.path.join(self.tmp.name, "messages.jsonl"), encoding="utf-8") as f:
            return f.read()


with open(os.path.join(os.path.dirname(__file__), "..", "docs", "commands.json"), encoding="utf-8") as f:
    COMMANDS = json.load(f)
TYPES = {"str": str, "base64": str, "int": int, "uint": int, "list": list, "map": dict, "list-or-map": (list, dict)}


def schema_problems(message, direction):
    """Names or types in a message that the exe's own reader/writer does not have."""
    # The one request builder the extraction missed; it carries just the player id.
    fields = COMMANDS[message["msgid"]].get(direction, [["pid", "uint"]])
    types = {}
    for name, kind in fields + [["msgid", "str"], ["rqid", "uint"], ["svrtype", "str"], ["client", "str"]]:
        types.setdefault(name, set()).add(kind)
    bad = []

    def walk(value):
        if isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, dict):
            for key, item in value.items():
                kinds = types.get(key)
                if kinds is None:
                    bad.append(f"{message['msgid']} {direction}: {key} is unknown")
                elif "?" not in kinds and not any(isinstance(item, TYPES[k]) for k in kinds):
                    bad.append(f"{message['msgid']} {direction}: {key}={item!r} should be {kinds}")
                walk(item)
    walk(message)
    return bad
