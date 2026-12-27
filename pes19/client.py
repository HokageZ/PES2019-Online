"""A simulated PES 2019 client: the game's messages without the game.

It follows the rules read from the exe:
- requests carry a counting rqid, and only one per command name can be waiting;
- CMD_WATCH_* is never sent, the client just listens for it with rqid 0;
- CMD_REQWATCHL_* is sent once, then keeps a table updated by ADD / UPDATE / DEL.
"""
import asyncio
import base64
import hashlib
from collections import deque

from . import mpack, ncl


class GameClient:
    def __init__(self, encrypted=True, svrtype="MENU"):
        self.encrypted, self.svrtype = encrypted, svrtype
        self.log = deque(maxlen=500)      # ("request" or "response", message)
        self.unexpected = []
        self.on_close = lambda: None
        self._decoder = ncl.Decoder()
        self._rqid = self._sequence = 0
        self._waiting, self._watches, self._lists = {}, {}, {}

    async def connect(self, host, port):
        self._reader, self._writer = await asyncio.open_connection(host, port)
        self._task = asyncio.create_task(self._read())
        return self

    def _next_sequence(self):
        self._sequence += 1
        return self._sequence

    async def ask(self, name, /, **fields):
        if name in self._waiting:
            raise RuntimeError(f"{name} is already waiting for a reply")
        if self._task.done():
            raise ConnectionError("not connected")
        self._rqid += 1
        message = {"msgid": name, "rqid": self._rqid, "svrtype": self.svrtype, "client": "NETCLIENT", **fields}
        self.log.append(("request", message))
        future = asyncio.get_running_loop().create_future()
        self._waiting[name] = self._rqid, future
        try:
            for packet in ncl.encode_message(mpack.pack(message), self._next_sequence, self.encrypted):
                self._writer.write(packet)
            return await asyncio.wait_for(future, 5)
        finally:
            self._waiting.pop(name, None)

    def watch(self, name, callback):
        self._watches[name] = callback

    async def watch_list(self, name, callback, /, **fields):
        """Subscribe; callback gets the whole table {key: row} after every change."""
        self._lists[name] = [self._rqid + 1, {}, callback]
        reply = await self.ask(name, **fields)
        if reply["result"] != "NOERR":
            self._lists.pop(name, None)
        return reply

    def unwatch(self, name):
        self._watches.pop(name, None)
        self._lists.pop(name, None)

    async def _read(self):
        try:
            while data := await self._reader.read(4096):
                for raw, _ in self._decoder.feed(data):
                    self._dispatch(mpack.unpack(raw))
        except (ConnectionError, ncl.ProtocolError, mpack.MsgpackError):
            pass
        finally:
            for _, future in self._waiting.values():
                if not future.done():
                    future.set_exception(ConnectionError("server hung up"))
            self._writer.close()
            self.on_close()

    def _dispatch(self, message):
        self.log.append(("response", message))
        name, rqid = message["msgid"], message["rqid"]
        known = False
        if name in self._lists and self._lists[name][0] == rqid and message["result"] == "NOERR":
            known, (_, table, callback) = True, self._lists[name]
            for row in message["list_data"]:
                key = row[message["list_key_name"]]
                table.pop(key, None)
                if message["list_type"] in ("ADD", "UPDATE"):
                    table[key] = row
            callback(dict(sorted(table.items())))
        if name in self._waiting and self._waiting[name][0] == rqid:
            known = True
            if not self._waiting[name][1].done():
                self._waiting[name][1].set_result(message)
        elif name in self._watches and rqid == 0:
            known = True
            self._watches[name](message)
        if not known:
            self.unexpected.append(message)

    async def close(self):
        self._writer.close()
        await asyncio.gather(self._task, return_exceptions=True)


def answer(checksum, challenge):
    """How the game turns a database checksum into player_hash / entry_hash."""
    return base64.b64encode(hashlib.md5(challenge + base64.b64decode(checksum)[:16]).digest()).decode()


class SimulatedPlayer:
    """Drives a GameClient through the same steps the game's menus take."""

    def __init__(self, name, player_sum, entry_sum, encrypted=True):
        self.name, self.player_sum, self.entry_sum = name, player_sum, entry_sum
        self.encrypted, self.pid, self.menu = encrypted, 0, None

    async def _login(self, client):
        await client.ask("CMD_GET_SERVER_ENV")
        reply = await client.ask("CMD_GET_CHALLENGECODE")
        challenge = base64.b64decode(reply["challenge_code"])
        reply = await client.ask(
            "CMD_LOGIN", username=self.name, hash=base64.b64encode(bytes(16)).decode(), platform="PC",
            parabin={"player_hash": answer(self.player_sum, challenge), "entry_hash": answer(self.entry_sum, challenge)})
        return reply["result"]

    async def go_online(self, host, gate_port):
        """Gate, account server, menu server, online mode. Returns the result code."""
        gate = await GameClient(self.encrypted, "GATE").connect(host, gate_port)
        listing = await gate.ask("CMD_GET_SVRLIST", timeout=10, lang="EN")
        await gate.close()
        servers = {s["svrtype"]: s for s in listing["svrlist"]}
        for role in ("ACCOUNT", "MENU"):
            client = await GameClient(self.encrypted, role).connect(servers[role]["svraddr"], servers[role]["svrport"])
            result = await self._login(client)
            if result != "NOERR":
                await client.close()
                return result
            if role == "ACCOUNT":
                await client.close()
        self.menu = client
        players = await client.ask("CMD_GET_PLAYERLIST")
        self.pid = players["player_data"]["pid"]
        await client.ask("CMD_SET_CURRENTPLAYER", pid=self.pid)
        return (await client.ask("CMD_JOIN_ONLINE_MODE", pid=self.pid, online_mode="FREE"))["result"]

    async def stock_check(self):
        """The game does this once, after CMD_JOIN_ONLINE_MODE and before the lobby list."""
        return (await self.menu.ask("CMD_CHECK_CHEAT", pid=self.pid, param_check_sum=self.player_sum,
                                    entry_check_sum=self.entry_sum))["result"]
