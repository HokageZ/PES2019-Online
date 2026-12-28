"""Host / Join between PCs, over a friend network made of queues."""
import asyncio
import socket
import base64
import json
import os
import unittest

from pes19 import RULES, friends as f
from pes19.friends import Friends, make_code, player_id, read_code
from pes19.server import (CODE_NAME, CODE_ROW, FIRST_NAME, FRIEND_ROWS, HOST, HOST_NAME, HOST_ROW, HOST_TEAM, JOIN, JOIN_TEAM, RESTART_NAME, SHARE_NAME, SHARE_ROW,
                          RESTART_ROW, WHY_NAME, WHY_ROW, Server, lobby_name)
from pes19.presence import State
from pes19.steady import Steady
from pes19.stock import StockRule
from pes19.tunnel import HEAD, ME, NOWHERE, pack_address, port_of

from . import test_relay
from .helpers import CHALLENGE, EDITED, STOCK, ServerCase, schema_problems, settle
from pes19.client import SimulatedPlayer


class Channel:
    """The behaviour of net.Channel, without a network."""

    def __init__(self, peer):
        self.peer, self.inbox, self.other, self.closed = peer, asyncio.Queue(), None, False
        self.on_packet = lambda packet: None
        self.sent, self.steady = [], Steady(None, None, None)

    def send(self, message):
        if not self.closed:
            self.sent.append(message)
            self.other.inbox.put_nowait(message)

    def send_packet(self, packet):
        if not self.closed:
            self.other.on_packet(packet)

    async def receive(self):
        message = await self.inbox.get()
        if message is None:
            self.closed = True
        return message

    def close(self):
        if not self.closed:
            self.closed = True
            self.inbox.put_nowait(None)
            self.other.inbox.put_nowait(None)


class Network(dict):
    """address -> Server"""


class Node:
    def __init__(self, network, address):
        self.network, self.address, self.calls = network, address, []

    async def dial(self, address, timeout=0):
        if address not in self.network:
            raise ConnectionError("away")
        here, there = Channel(address), Channel(self.address)
        here.other, there.other = there, here
        self.calls.append((here, asyncio.create_task(self.network[address].welcome(there))))
        return here


class Clipboard:
    def __init__(self):
        self.text = ""

    def copy(self, text):
        self.text = text
        return True

    def paste(self):
        return self.text


class Codes(unittest.TestCase):
    def test_round_trip_inside_a_chat_message(self):
        code = make_code(b"a" * 32, b"s" * 10)
        self.assertEqual(read_code(f"yalla join!! {code} \r\n"), (b"a" * 32, b"s" * 10))

    def test_wrong_codes(self):
        code = make_code(bytes(range(32)), b"s" * 10)
        swapped = code[:10] + ("A" if code[10] != "A" else "B") + code[11:]
        for bad in ("", None, 5, "PES19-", code[:-1], code + "A", swapped, code.lower()):
            self.assertIsNone(read_code(bad), bad)

    def test_player_ids_fit_the_game(self):
        ids = {player_id(bytes([i]) * 32) for i in range(200)}
        self.assertEqual(len(ids), 200)
        self.assertTrue(all(0 < i < 2 ** 31 for i in ids))

    def test_names_from_outside_are_cleaned(self):
        self.assertEqual([f.clean_name(n) for n in ("ana\n\0", "x" * 90, None, "  ", "عمر")],
                         ["ana", "x" * 15, "Player", "Player", "عمر"])


def place_of(player):
    """(IP address, port) in a player's row."""
    data = base64.b64decode(player["host_addr"]["sa_data"])
    return socket.inet_ntoa(data[4:8]), port_of(player["host_addr"])


class Port(asyncio.DatagramProtocol):
    """The UDP port of a game."""

    @classmethod
    async def open(cls):
        self = cls()
        self.got = []
        self.transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(lambda: self, local_addr=("127.0.0.1", 0))
        self.number = self.transport.get_extra_info("sockname")[1]
        return self

    def datagram_received(self, data, sender):
        self.got.append((data, sender))

    def to(self, player, data):
        self.transport.sendto(data, place_of(player))


class FriendsCase(ServerCase):
    """PCs of friends, with a game on each."""

    async def asyncSetUp(self):
        self.network = Network()
        await super().asyncSetUp()

    async def boot(self, **config):
        return await self.pc("host") if not self.network else await super().boot(**config)

    async def pc(self, name, edited=False):
        """One more PC with the mod, on the same friend network."""
        address = name.encode().ljust(32, b".")
        folder = os.path.join(self.tmp.name, name)
        os.makedirs(folder)
        server = Server({"gate_port": 0, "account_port": 0, "menu_port": 0, "allow_local": True}, StockRule(CHALLENGE),
                        folder, Friends(os.path.join(folder, "friends.json"), name), Node(self.network, address),
                        Clipboard(), lambda: not edited)
        await server.start()
        self.addAsyncCleanup(server.stop)
        self.network[address] = server
        return server

    async def game(self, server, sums=STOCK):
        """A game on that PC. Every copy sends the same user name, as the real ones do."""
        player = SimulatedPlayer("100000000000001", sums["player_sum"], sums["entry_sum"])
        self.assertEqual(await player.go_online("127.0.0.1", server.ports["gate"]), "NOERR")
        self.addAsyncCleanup(player.menu.close)
        self.assertEqual(await player.stock_check(), "NOERR")
        self.assertEqual((await player.menu.ask("CMD_GET_LOBBYLIST"))["result"], "NOERR")
        return player

    async def pick(self, player, row):
        return (await player.menu.ask("CMD_JOIN_LOBBY", pid=player.pid, lobby_id=row))["result"]

    async def told(self, player, row, title):
        """Choosing that row leads into the player's own empty lobby, with this text on the way in."""
        self.assertEqual(await self.pick(player, row), "NOERR")
        self.assertEqual((await player.menu.ask("CMD_GET_LOBBYINFO", lobby_id=1))["title"], title)

    async def names(self, player):
        reply = await player.menu.ask("CMD_GET_LOBBYLIST")
        self.assertEqual(reply["lobby_list_num"], len(reply["lobby_list"]))
        return [r["name"] for r in reply["lobby_list"]]

    async def together(self, kind=JOIN, name="guest"):
        """host hosts, guest joins with the copied code; both are in the room list."""
        self.guest = await self.pc(name)
        host, guest = await self.game(self.server), await self.game(self.guest)
        self.assertEqual(await self.pick(host, HOST_ROW), "NOERR")
        self.guest.clipboard.text = "come: " + self.server.clipboard.text
        self.guest.choice = lambda: kind
        self.assertEqual(await self.pick(guest, CODE_ROW), "NOERR")
        return host, guest


class HostAndJoin(FriendsCase):
    async def test_games_reach_each_other_without_learning_addresses(self):
        host, guest = await self.together()
        third_pc = await self.pc("third")
        third = await self.game(third_pc)
        third_pc.clipboard.text = self.server.clipboard.text
        self.assertEqual(await self.pick(third, CODE_ROW), "NOERR")
        ports, seen, games = {}, {}, {"host": host, "guest": guest, "third": third}
        for name, game in games.items():
            ports[name] = await Port.open()
            self.addCleanup(ports[name].transport.close)
            mine = pack_address("192.168.1.77", ports[name].number)
            await game.menu.ask("CMD_SEND_IPANDPORT_NTL", host_addr=mine, reflexive_addr=mine, relayed_addr=NOWHERE, ntl_nat_type=7)
        room = (await host.menu.ask("CMD_CREATEJOIN_ROOM", pid=host.pid, name="x", max_players=4))["room_id"]
        owner = await guest.menu.ask("CMD_GET_IPANDPORT_NTL", pid=host.pid)                # asked before joining
        for name, game in games.items():
            if game is not host:
                self.assertEqual((await game.menu.ask("CMD_JOIN_ROOM_NTL", pid=game.pid, room_id=room))["result"], "NOERR")
        for name, game in games.items():
            await game.menu.watch_list("CMD_REQWATCHL_ROOMPLAYERLIST_NTL", lambda t, n=name: seen.update({n: t}), room_id=room)
        await settle()
        self.assertEqual(seen["guest"][host.pid]["host_addr"], owner["host_addr"])
        self.assertEqual(seen["guest"][guest.pid]["host_addr"], pack_address("192.168.1.77", ports["guest"].number))
        for a in games:                                        # everyone to everyone, also guest to guest
            for b in games:
                if a != b:
                    ports[a].to(seen[a][games[b].pid], f"{a}>{b}".encode() * 20)
        await asyncio.sleep(0.2)
        for b in games:
            back = {place_of(seen[b][games[a].pid]): f"{a}>{b}".encode() * 20 for a in games if a != b}
            self.assertEqual({sender: data for data, sender in ports[b].got}, back, b)     # from the address it knows
        for a in games:                       # both sides of a pair agree on whose address is lower
            for b in games:
                if games[a].pid < games[b].pid:
                    for kind in (str, socket.inet_aton):
                        self.assertLess(kind(ME), kind(place_of(seen[a][games[b].pid])[0]))
                        self.assertGreater(kind(ME), kind(place_of(seen[b][games[a].pid])[0]))
        ports["host"].got.clear()
        stranger = await Port.open()
        self.addCleanup(stranger.transport.close)
        stranger.to(seen["guest"][host.pid], b"not the game")
        self.guest.tunnel.send(HEAD.pack(third.pid, host.pid) + b"forged sender")
        await asyncio.sleep(0.1)
        self.assertEqual(ports["host"].got, [])
        for node in (self.server.node, self.guest.node, third_pc.node):
            for channel, _ in node.calls:
                self.assertNotIn("sa_data", json.dumps(channel.sent + channel.other.sent, default=str))

    async def test_notes_between_games(self):
        host, guest = await self.together()
        room = (await host.menu.ask("CMD_CREATEJOIN_ROOM", pid=host.pid, name="x", max_players=4))["room_id"]
        await guest.menu.ask("CMD_JOIN_ROOM_NTL", pid=guest.pid, room_id=room)
        notes = {}
        for name, game in (("host", host), ("guest", guest)):
            game.menu.watch("CMD_WATCH_SYSTEM_NOTICE", lambda m, n=name: notes.setdefault(n, []).append(m["data"]))
        for game, other in ((host, guest), (guest, host)):
            reply = await game.menu.ask("CMD_SEND_SYSTEM_NOTICE", pid_list_num=1, pid_list=[other.pid], data=f"START:pid={game.pid};time=1;")
            self.assertEqual(reply["result"], "NOERR")
        self.assertEqual((await host.menu.ask("CMD_SEND_SYSTEM_NOTICE", pid_list=5, data="x"))["result"], "ERR_INVALIDARG")
        await settle()
        self.assertEqual(notes, {"guest": [f"START:pid={host.pid};time=1;"], "host": [f"START:pid={guest.pid};time=1;"]})
        news = []
        for name in ("CMD_WATCH_ENTRY_GAME", "CMD_WATCH_DECIDE_GAMEENV"):
            guest.menu.watch(name, lambda m, n=name: news.append(n))
        await guest.menu.ask("CMD_SEND_SYSTEM_NOTICE", pid_list_num=1, pid_list=[host.pid], data=f"END:pid={guest.pid};time=2;")
        await asyncio.sleep(0.5)                                          # connected: the room once more
        self.assertEqual(sorted(news), ["CMD_WATCH_DECIDE_GAMEENV", "CMD_WATCH_ENTRY_GAME"])

    async def test_code_then_room_then_both_see_each_other(self):
        host, guest = await self.together()
        self.assertNotEqual(host.pid, guest.pid)
        seen = {}
        reply = await guest.menu.watch_list("CMD_REQWATCHL_ROOMLIST", lambda t: seen.update(rooms=t), pid=guest.pid)
        self.assertEqual(schema_problems(reply, "response"), [])
        room = (await host.menu.ask("CMD_CREATEJOIN_ROOM", pid=host.pid, name="Friday", max_players=4))["room_id"]
        await settle()
        self.assertEqual([r["name"] for r in seen["rooms"].values()], ["Friday"])
        reply = await guest.menu.ask("CMD_JOIN_ROOM_NTL", pid=guest.pid, room_id=room)
        self.assertEqual((reply["result"], reply["room_owner"]["pname"]), ("NOERR", {"name": "host"}))
        members = await guest.menu.watch_list("CMD_REQWATCHL_ROOMPLAYERLIST_NTL", lambda t: None, room_id=room)
        self.assertEqual({m["pid"]: m["pname"]["name"] for m in members["list_data"]}, {host.pid: "host", guest.pid: "guest"})
        self.assertEqual((await guest.menu.ask("CMD_ENTRY_GAME", pid=guest.pid, side="AWAY"))["entryflag"], "YES")

    async def test_friends_are_remembered_and_need_no_code_again(self):
        host, guest = await self.together()
        await guest.menu.ask("CMD_LEAVE_LOBBY", pid=guest.pid)
        self.guest.clipboard.text = ""
        self.assertEqual(await self.names(guest), ["host - HOSTING", CODE_NAME])
        self.assertEqual(await self.pick(guest, FRIEND_ROWS), "NOERR")
        again = Friends(self.guest.friends.path)
        self.assertEqual((list(again.known.values()), again.key), (["host"], self.guest.friends.key))
        self.assertEqual(list(self.server.friends.known.values()), ["guest"])

    async def test_the_pressed_card_decides_what_the_list_shows(self):
        self.server.friends.remember(b"k" * 32, "karim")
        player = await self.game(self.server)

        self.server.choice = lambda: HOST
        self.assertEqual(await self.names(player), [HOST_NAME, "karim - OFFLINE", SHARE_NAME])
        self.server.choice = lambda: JOIN
        self.assertEqual(await self.names(player), ["karim - OFFLINE", CODE_NAME])
        self.assertEqual((await player.menu.ask("CMD_GET_LOBBYINFO", lobby_id=1))["has_info"], "NO")
        await self.told(player, HOST_ROW, "YOUR FRIENDS CAN JOIN YOU NOW")
        await player.menu.ask("CMD_LEAVE_LOBBY")
        self.assertEqual((await player.menu.ask("CMD_GET_LOBBYINFO", lobby_id=1))["has_info"], "NO")

    async def test_the_code_is_copied_only_for_new_friends(self):
        self.server.choice, code = lambda: HOST, self.server.friends.code(self.server.node.address)
        player = await self.game(self.server)
        self.assertEqual(await self.names(player), [FIRST_NAME])                       # one row: the game goes straight in
        await self.told(player, HOST_ROW, "YOUR FRIEND CODE IS COPIED")
        self.assertEqual(self.server.clipboard.text, code)
        self.server.friends.remember(b"k" * 32, "karim")
        self.server.clipboard.text = "something of mine"
        await self.names(player)
        for row, title in ((HOST_ROW, "YOUR FRIENDS CAN JOIN YOU NOW"), (FRIEND_ROWS, "YOUR FRIEND IS OFFLINE")):
            await self.told(player, row, title)
            self.assertEqual((self.server.clipboard.text, self.server.about()["state"]), ("something of mine", "HOSTING"))
        await self.told(player, SHARE_ROW, "YOUR FRIEND CODE IS COPIED")
        self.assertEqual((self.server.clipboard.text, self.server.about()["state"]), (code, "HOSTING"))

    async def test_a_friend_chosen_behind_host_can_join(self):
        self.server.choice, pc = lambda: HOST, await self.pc("guest")
        pc.choice = lambda: JOIN
        for a, b in ((self.server, pc), (pc, self.server)):
            a.friends.remember(b.node.address, b.friends.name)
        host, guest = await self.game(self.server), await self.game(pc)
        self.assertEqual(await self.names(host), [HOST_NAME, "guest - ONLINE", SHARE_NAME])
        await self.told(host, FRIEND_ROWS, "YOUR FRIEND CAN JOIN YOU NOW")
        self.assertFalse(any(s.remote for s in self.server._sessions))                 # hosting, not joining them
        pc.presence.states.clear()                                                     # what they knew was from before
        self.assertEqual(await self.names(guest), ["host - HOSTING", CODE_NAME])       # without any code
        self.assertEqual(await self.pick(guest, FRIEND_ROWS), "NOERR")
        self.assertEqual(len([s for s in self.server._sessions if s.friend]), 1)
        for state, title in (("HOSTING", "YOUR FRIEND IS HOSTING TOO"), ("PLAYING", "YOUR FRIEND CAN JOIN YOU NOW"),
                             ("NEEDS UPDATE", "YOUR FRIEND NEEDS THE UPDATE"), ("YOU NEED UPDATE", "YOU NEED THE UPDATE")):
            self.server.presence.states[pc.node.address] = State(state)
            self.assertEqual(self.server._host_for(pc.node.address)["title"], title)

    async def test_edited_players_are_offered_a_restart(self):
        pc, restarts = await self.pc("edited", edited=True), []
        pc.restart = lambda: restarts.append(1)
        player = await self.game(pc)
        self.assertEqual([r["name"] for r in (await player.menu.ask("CMD_GET_LOBBYLIST"))["lobby_list"]],
                         ["RESTART WITH NORMAL PLAYERS", "WHY? ABOUT MY EDITED PLAYERS"])      # two, or the game doesn't ask
        await self.told(player, WHY_ROW, "YOU HAVE EDITED PLAYERS")
        self.assertEqual(restarts, [])
        await self.pick(player, RESTART_ROW)
        self.assertEqual(restarts, [1])

    def test_names_that_fit_the_lobby_list(self):
        self.assertEqual(lobby_name("محمد عبد الرحمن", "HOSTING"), "محمد عبد الر - HOSTING")
        self.assertEqual(lobby_name("x" * f.MAX_NAME, "OFFLINE"), "x" * f.MAX_NAME + " - OFFLINE")
        for name in (RESTART_NAME, WHY_NAME, FIRST_NAME, HOST_NAME, SHARE_NAME, CODE_NAME):
            self.assertEqual(lobby_name(name), name)

    async def test_a_new_code_leads_straight_in_only_while_they_host(self):
        host, pc = await self.game(self.server), await self.pc("guest")
        pc.choice = lambda: JOIN
        guest = await self.game(pc)
        self.assertEqual(await self.names(guest), [CODE_NAME])                         # nothing copied, nobody known
        pc.clipboard.text = self.server.friends.code(self.server.node.address)
        self.assertEqual(await self.names(guest), ["host - ONLINE", CODE_NAME])        # saved, and we know their name
        self.assertEqual(Friends(pc.friends.path).codes, {self.server.node.address: self.server.friends.secret})
        self.assertEqual(list(self.server.friends.known.values()), ["guest"])          # they have us as well
        await self.pick(host, HOST_ROW)
        pc.friends.forget(self.server.node.address)
        pc.presence.states.clear()
        self.assertEqual(await self.names(guest), ["host - HOSTING"])                  # one row: the game takes it
        self.assertEqual(await self.pick(guest, FRIEND_ROWS), "NOERR")
        room = await host.menu.ask("CMD_CREATEJOIN_ROOM", pid=host.pid, name="x", max_players=4)
        state = await pc.presence.ask(self.server.node.address)
        self.assertEqual((room["result"], state.state, state.players, state.size), ("NOERR", "HOSTING", 1, 4))

    async def test_a_code_is_saved_while_the_friend_is_offline(self):
        pc = await self.pc("guest")
        pc.choice, guest = lambda: JOIN, await self.game(pc)
        pc.clipboard.text = make_code(b"z" * 32, b"s" * 10)
        self.assertEqual(await self.names(guest), [f"New {pc.clipboard.text[6:10]} - OFFLINE", CODE_NAME])
        await self.told(guest, FRIEND_ROWS, "YOUR FRIEND IS OFFLINE")
        self.assertEqual(pc.friends.secret_of(b"z" * 32), b"s" * 10)

    async def test_join_opens_the_kind_of_lobby_the_friend_is_in(self):
        pc, asked = await self.pc("guest"), []
        pc.choice, pc.join_team, self.server.choice = lambda: JOIN, asked.append, lambda: HOST_TEAM
        host, guest = await self.game(self.server), await self.game(pc)
        await self.pick(host, HOST_ROW)
        pc.clipboard.text = self.server.clipboard.text
        self.assertEqual(await self.names(guest), ["host - HOSTING TEAM"])
        await self.told(guest, FRIEND_ROWS, "YOUR FRIEND IS READY FOR YOU")            # the guest's game is in the other kind
        self.assertEqual(asked, [True, True])                                          # once the list said it, once the host
        self.assertEqual(len([s for s in self.server._sessions if s.friend]), 0)
        pc.choice = lambda: JOIN_TEAM
        self.assertEqual(await self.names(guest), ["host - HOSTING TEAM", CODE_NAME])
        self.assertEqual(await self.pick(guest, FRIEND_ROWS), "NOERR")
        self.assertEqual(len([s for s in self.server._sessions if s.friend]), 1)
        await guest.menu.ask("CMD_LEAVE_LOBBY")
        self.server.choice = lambda: HOST                                              # and back again
        await self.told(guest, FRIEND_ROWS, "YOUR FRIEND IS READY FOR YOU")
        self.assertEqual(asked, [True, True, False])

    async def test_a_team_room_with_its_relay(self):
        self.server.choice = lambda: HOST_TEAM
        host, guest = await self.together(JOIN_TEAM)
        for player in (host, guest):
            self.assertEqual((await player.menu.ask("CMD_GET_GAMERELAY"))["result"], "ERR_NOTINROOM")
        room = (await host.menu.ask("CMD_CREATEJOIN_ROOM", pid=host.pid, name="x", max_players=22, match_type="MULTI",
                                    use_original_player="YES"))["room_id"]
        self.assertEqual((await guest.menu.ask("CMD_JOIN_ROOM_NTL", room_id=room, password=""))["result"], "NOERR")
        games = []
        for player, server in ((host, self.server), (guest, self.guest)):
            relay = (await player.menu.ask("CMD_GET_GAMERELAY"))["gamerelay"]
            self.assertEqual((relay["ip_addr"], relay["port"]), server.door.place)     # each on their own PC
            port = await Port.open()
            game = test_relay.Game(lambda p, port=port, relay=relay: port.transport.sendto(p, (relay["ip_addr"], relay["port"])),
                                   asyncio.get_running_loop().time)
            port.datagram_received = lambda data, sender, game=game: game.received(data)
            games.append(game)

        async def ticks(count=8):
            for _ in range(count):
                for game in games:
                    game.tick()
                await asyncio.sleep(0.02)
        await ticks()
        for game in games:
            game.open(5, 9, 14)
        await ticks()
        self.assertEqual([g.got[5][-1].hex() for g in games], ["00c182", "0081c2"])
        games[1].say(9, b"\xfa")
        games[0].say(14, (0x8000 | 2 << 9).to_bytes(2, "big") + b"hello")
        await ticks()
        self.assertEqual([g.got[9] for g in games], [[b"\x10\xfa"]] * 2)
        self.assertEqual(games[1].got[14], [b"\x40\x10hello"])
        self.assertEqual(self.guest.relays, {})                                        # one relay, the host's
        await guest.menu.close()                                                       # their game crashes
        games.pop()
        await ticks()
        self.assertEqual(games[0].got[5][-1].hex(), "00c1")
        await host.menu.ask("CMD_LEAVE_ROOM", room_id=room)
        self.assertEqual(self.server.relays, {})

    async def test_versions_that_can_not_play_together(self):
        for theirs, state, title, there in ((RULES - 1, "NEEDS UPDATE", "YOUR FRIEND NEEDS THE UPDATE", "YOU NEED UPDATE"),
                                            (RULES + 1, "YOU NEED UPDATE", "YOU NEED THE UPDATE", "NEEDS UPDATE")):
            with self.subTest(theirs):
                self.server.presence.rules = theirs                    # the guest is this version
                host, guest = await self.together(name=f"guest{theirs}")
                self.assertEqual(await self.names(guest), [f"host - {state}", CODE_NAME])
                await self.told(guest, FRIEND_ROWS, title)
                self.assertEqual(len([s for s in self.server._sessions if s.friend]), 0)
                self.assertEqual((await self.server.presence.ask(self.guest.node.address)).state, there)
                await guest.menu.close()
                await host.menu.close()
    async def test_an_old_version_says_how_far_its_update_is(self):
        self.server.presence.rules = RULES + 1
        looked = []

        class Updater:
            ready = False
            look = staticmethod(lambda: looked.append(1))
        host, guest = await self.together()
        self.guest.updater = Updater()
        await self.names(guest)
        await self.told(guest, FRIEND_ROWS, "YOU NEED THE UPDATE")
        self.assertIn("is loading now", (await guest.menu.ask("CMD_GET_LOBBYINFO", lobby_id=1))["sentence_info"])
        Updater.ready = True
        await self.told(guest, FRIEND_ROWS, "YOUR UPDATE IS READY")
        self.assertEqual(len(looked), 2)
        self.server.presence.rules = RULES
        await self.pick(guest, FRIEND_ROWS)                                            # no update needed: nobody looks
        self.assertEqual(len(looked), 2)

    async def test_which_version_is_older(self):
        version = self.server.presence.version
        self.server.presence.rules = RULES
        self.assertEqual([version({}), version({"rules": RULES}), version({"rules": "x"}), version({"rules": RULES + 1})],
                         ["NEEDS UPDATE", None, "NEEDS UPDATE", "YOU NEED UPDATE"])

    async def test_a_version_that_does_not_say_which_it_is(self):
        self.server.about, about = lambda: {k: v for k, v in about().items() if k != "rules"}, self.server.about     # 0.2.0
        host, guest = await self.together()
        self.assertEqual(await self.names(guest), ["host - NEEDS UPDATE", CODE_NAME])

    async def test_packets_are_sent_twice_when_both_can(self):
        host, guest = await self.together()
        here = self.guest.node.calls[-1][0]
        self.assertTrue(here.steady.on and here.other.steady.on)
        told = []
        self.server.on_line = self.guest.on_line = told.append
        here.on_report({"delay": 1})
        here.other.on_report({"delay": 2})
        self.assertEqual(told, [{"delay": 1}, {"delay": 2}])
        channel, other = Channel(b"g" * 32), Channel(b"h" * 32)          # 0.5.0 does not know it
        channel.other, other.other = other, channel
        self.server.friends.remember(other.peer, "Old")
        self.server.friends.remember(channel.peer, "Old")
        self.addAsyncCleanup(settle)
        task = asyncio.create_task(self.server.welcome(other))
        channel.send({"msgid": "HELLO", "rules": RULES, "team": False, "name": "Old", "secret": "", "player_hash": STOCK["player_sum"]})
        self.assertEqual((await channel.receive())["result"], "NOERR")
        self.assertFalse(other.steady.on)
        channel.close()
        await task

    async def test_who_is_listed_first(self):
        me = self.server.presence
        for i, (name, state) in enumerate((("zed", "HOSTING"), ("ana", "OFFLINE"), ("bob", "ONLINE"), ("cat", "PLAYING"), ("Abe", "ONLINE"))):
            self.server.friends.remember(bytes([i]) * 32, name)
            me.states[bytes([i]) * 32] = State(state)
        self.assertEqual([name for _, name, _ in me.listed()], ["zed", "Abe", "bob", "cat", "ana"])

    async def test_a_removed_friend_is_told_nothing(self):
        host, guest = await self.together()
        self.server.friends.forget(self.guest.node.address)
        self.assertEqual((await self.guest.presence.ask(self.server.node.address)).state, "OFFLINE")
        self.assertEqual(self.server.friends.known, {})
        self.server.friends.add(self.guest.node.address, self.guest.friends.secret)    # we change our mind
        self.assertEqual((await self.guest.presence.ask(self.server.node.address)).state, "HOSTING")

    async def test_no_code_no_entry(self):
        guest = await self.game(await self.pc("guest"))
        await self.told(guest, CODE_ROW, "NO FRIEND CODE COPIED")
        self.assertEqual(await self.pick(guest, 77), "ERR_LOBBYNOTFOUND")
        await self.pick(guest, HOST_ROW)                                               # copies my own code
        await self.told(guest, CODE_ROW, "THAT IS YOUR OWN CODE")

    async def test_stranger_with_the_address_only_is_refused(self):
        host = await self.game(self.server)
        await self.pick(host, HOST_ROW)
        stranger = await self.pc("stranger")
        player = await self.game(stranger)
        stranger.clipboard.text = make_code(self.server.node.address, b"wrong-code")
        await self.told(player, CODE_ROW, "THIS CODE IS NOT VALID ANY MORE")
        self.assertEqual((self.server.friends.known, stranger.friends.known), ({}, {}))

    async def test_forgotten_friend_cannot_use_the_old_code(self):
        host, guest = await self.together()
        old = self.server.friends.code(self.server.node.address)
        self.server.friends.forget(self.guest.node.address)
        self.guest.clipboard.text = old
        await self.told(guest, CODE_ROW, "THIS CODE IS NOT VALID ANY MORE")

    async def test_friend_who_is_away_or_not_hosting(self):
        host, guest = await self.together()
        await host.menu.ask("CMD_LEAVE_LOBBY", pid=host.pid)
        await guest.menu.ask("CMD_GET_LOBBYLIST")
        await self.told(guest, FRIEND_ROWS, "YOUR FRIEND IS NOT HOSTING YET")
        await guest.menu.ask("CMD_GET_LOBBYLIST")
        self.server._in_match = lambda: True
        self.server._hosting = lambda: True
        await self.told(guest, FRIEND_ROWS, "YOUR FRIEND IS IN A MATCH")
        await guest.menu.ask("CMD_GET_LOBBYLIST")
        del self.network[self.server.node.address]
        await self.told(guest, FRIEND_ROWS, "YOUR FRIEND IS OFFLINE")
        self.assertEqual(await self.pick(guest, HOST_ROW), "NOERR")                    # still works alone

    async def test_line_breaks(self):
        host, guest = await self.together()
        rooms = {}
        await host.menu.watch_list("CMD_REQWATCHL_ROOMLIST", rooms.update, pid=host.pid)
        room = (await guest.menu.ask("CMD_CREATEJOIN_ROOM", pid=guest.pid, name="Mine", max_players=2))["room_id"]
        await settle()
        self.assertEqual(self.server.online(), ["guest", "host"])
        self.guest.node.calls[-1][0].close()
        await settle()
        self.assertEqual((self.server.online(), self.server.hall.rooms), (["host"], {}))
        reply = await asyncio.wait_for(guest.menu.ask("CMD_JOIN_ROOM_NTL", pid=guest.pid, room_id=room), 2)
        self.assertEqual(reply["result"], "ERR_NOBLOCKBELONG")                         # told, not left waiting

    async def test_a_friends_pc_may_only_ask_for_lobby_things(self):
        await self.together()
        for bad in ({"msgid": "CMD_LOGIN", "username": "x"}, {"msgid": "CMD_GET_LOBBYLIST"}, {"no": "msgid"}, {"msgid": 5}):
            line = await self.guest.node.dial(self.server.node.address)
            line.send({"msgid": "HELLO", "name": "guest", "secret": "", "rules": RULES})
            self.assertEqual((await line.receive())["result"], "NOERR")
            line.send(bad)
            self.assertIsNone(await asyncio.wait_for(line.receive(), 2), bad)

    async def test_a_friends_pc_may_only_say_lobby_things(self):
        host, guest = await self.together()
        [session] = [s for s in self.server._sessions if s.friend]
        session.link.send({"msgid": "CMD_WATCH_TEXTCHAT", "rqid": 0, "result": "NOERR", "statement": "hi"})
        session.link.send({"msgid": "CMD_GET_SVRLIST", "rqid": 0, "result": "NOERR"})
        await settle()
        names = [m["msgid"] for m in guest.menu.unexpected]
        self.assertEqual(names, ["CMD_WATCH_TEXTCHAT"])

    async def test_broken_hello(self):
        host = await self.game(self.server)
        await self.pick(host, HOST_ROW)
        for hello in ({"msgid": "X"}, {"msgid": "HELLO", "secret": 7}, {"msgid": "HELLO", "secret": "zz"}, {"msgid": "HELLO"}):
            line = await Node(self.network, b"?" * 32).dial(self.server.node.address)
            line.send(hello)
            reply = await asyncio.wait_for(line.receive(), 2)
            self.assertIn(reply and reply["result"], (None, "ERR_NOTREGISTERED"), hello)

    async def test_calling_twice_replaces_the_first(self):
        await self.together()
        line = await self.guest.node.dial(self.server.node.address)
        line.send({"msgid": "HELLO", "name": "guest", "secret": "", "rules": RULES})
        self.assertEqual((await line.receive())["result"], "NOERR")
        self.assertEqual(self.server.online(), ["guest", "host"])

    async def test_hosts_own_stock_players_are_the_standard(self):
        host, guest = await self.together()
        edited = await self.game(await self.pc("edited", edited=True), {**STOCK, "player_sum": EDITED})
        self.network[b"edited".ljust(32, b".")].clipboard.text = self.server.clipboard.text
        self.assertEqual(await self.pick(edited, CODE_ROW), "NOERR")                   # never refused
        self.assertEqual(self.server.edited(), ["edited"])
        room = (await host.menu.ask("CMD_CREATEJOIN_ROOM", pid=host.pid, name="x", max_players=4))["room_id"]
        for player, result in ((edited, "ERR_PARAMCHECK_FAILED"), (guest, "NOERR")):   # but cannot play with them
            self.assertEqual((await player.menu.ask("CMD_JOIN_ROOM_NTL", pid=player.pid, room_id=room))["result"], "NOERR")
            self.assertEqual((await player.menu.ask("CMD_ENTRY_GAME", pid=player.pid, side="AWAY"))["result"], result)

    async def test_edited_players_never_become_the_standard(self):
        server = await self.pc("edited", edited=True)
        await self.game(server, {**STOCK, "player_sum": EDITED})
        self.assertEqual(server.stock.approved, [])

    async def test_secrets_stay_out_of_the_log(self):
        await self.together()
        for name in ("host", "guest"):
            with open(os.path.join(self.tmp.name, name, "messages.jsonl"), encoding="utf-8") as file:
                text = file.read()
            for hidden in (self.server.friends.secret.hex(), self.server.friends.key.hex(), self.server.clipboard.text):
                self.assertNotIn(hidden, text)


if __name__ == "__main__":
    unittest.main()
