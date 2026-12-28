"""Simulated players meeting in lobbies and rooms."""
import logging
import unittest

from pes19.server import OPEN_COMMANDS, Server
from pes19.stock import StockRule
from tests.helpers import CHALLENGE, EDITED, STOCK, ServerCase, schema_problems, settle

ADDRESS = {"address_family": 2, "sa_data": "AAECAwQF"}


class Lobby(ServerCase):
    async def in_lobby(self, name, **kw):
        """A player in the lobby, watching everything the game watches."""
        p = await self.player(name, **kw)
        self.assertEqual(p.result, "NOERR")
        p.rooms, p.members, p.chat, p.env, p.states, p.entries = {}, {}, [], [], [], []
        p.menu.watch("CMD_WATCH_TEXTCHAT", p.chat.append)
        p.menu.watch("CMD_WATCH_DECIDE_GAMEENV", p.env.append)
        p.menu.watch("CMD_WATCH_ROOMSTATE", p.states.append)
        p.menu.watch("CMD_WATCH_ENTRY_GAME", p.entries.append)
        lobby = (await p.menu.ask("CMD_GET_LOBBYLIST"))["lobby_list"][0]["lobby_id"]
        await self.ok(p, "CMD_JOIN_LOBBY", lobby_id=lobby)
        await p.menu.watch_list("CMD_REQWATCHL_ROOMLIST", lambda t: setattr(p, "rooms", t))
        return p

    async def ok(self, p, name, /, **fields):
        reply = await p.menu.ask(name, **fields)
        self.assertEqual(reply["result"], "NOERR", name)
        return reply

    async def fails(self, code, p, name, /, **fields):
        self.assertEqual((await p.menu.ask(name, **fields))["result"], code, name)

    async def watch_room(self, p, room_id):
        await p.menu.watch_list("CMD_REQWATCHL_ROOMPLAYERLIST_NTL", lambda t: setattr(p, "members", t), room_id=room_id)

    async def pair(self, **room):
        ana, ben = await self.in_lobby("ana"), await self.in_lobby("ben")
        fields = {"name": "Friday night", "max_players": 2, "use_original_player": "NO", **room}
        room_id = (await self.ok(ana, "CMD_CREATEJOIN_ROOM", **fields))["room_id"]
        await self.watch_room(ana, room_id)
        await self.ok(ben, "CMD_JOIN_ROOM_NTL", room_id=room_id, password=room.get("password", ""))
        await self.watch_room(ben, room_id)
        await settle()
        return ana, ben, room_id

    async def test_two_players_meet_and_take_sides(self):
        ana, ben, room_id = await self.pair()
        self.assertEqual(ben.rooms[room_id]["gamer_num"], 2)
        self.assertEqual(ana.members, ben.members)
        self.assertEqual([m["pname"]["name"] for m in ana.members.values()], ["ana", "ben"])
        self.assertEqual([m["is_owner"] for m in ben.members.values()], ["YES", "NO"])

        for p, side in ((ana, "HOME"), (ben, "AWAY")):
            self.assertEqual(await p.stock_check(), "NOERR")
            self.assertEqual((await self.ok(p, "CMD_ENTRY_GAME", entry="YES", side=side))["entryflag"], "YES")
        await settle()
        self.assertEqual({m["side"] for m in ana.members.values()}, {"HOME", "AWAY"})
        self.assertEqual(ben.entries[-1]["entry_count"], 2)

        await self.ok(ana, "CMD_SET_GAMEENV", game_env={"gametime": 5, "injury": "OFF"})
        await self.fails("ERR_NOTROOMOWNER", ben, "CMD_SET_GAMEENV", game_env={"gametime": 30})
        await self.ok(ben, "CMD_SEND_TEXTCHAT", channel="ROOM", statement="good luck", list_flg="NO", list_pid=[])
        await settle()
        self.assertEqual(ben.env[-1]["game_env"]["gametime"], 5)
        self.assertEqual((ana.chat[-1]["name"], ana.chat[-1]["statement"]), ("ben", "good luck"))

    async def test_every_message_matches_the_exe(self):
        ana, ben, room_id = await self.pair(password="1234")
        await self.ok(ana, "CMD_SEND_IPANDPORT_NTL", host_addr=ADDRESS, reflexive_addr=ADDRESS,
                      relayed_addr=ADDRESS, ntl_nat_type=1)
        self.assertEqual((await self.ok(ben, "CMD_GET_IPANDPORT_NTL", pid=ana.pid))["host_addr"], ADDRESS)
        for p, side in ((ana, "HOME"), (ben, "AWAY")):
            await p.stock_check()
            await self.ok(p, "CMD_ENTRY_GAME", entry="YES", side=side)
        await self.ok(ana, "CMD_SET_GAMEENV", game_env={"gametime": 15})
        await self.ok(ana, "CMD_SET_ROOM_OPTION", pid=ana.pid, name="Renamed", password="")
        await self.ok(ana, "CMD_SEND_TEXTCHAT", channel="BLOCK", statement="hi", list_flg="NO", list_pid=[])
        await self.ok(ben, "CMD_GET_BLOCKLIST")
        await self.ok(ben, "CMD_GET_LOBBYINFO", lobby_id=1)
        await self.ok(ben, "CMD_GET_ENTRY_GAME", pid=ben.pid)
        await self.ok(ben, "CMD_LEAVE_GAME", pid=ben.pid)
        await self.ok(ana, "CMD_LEAVE_ROOM", error_code="NOERR")
        await self.ok(ben, "CMD_LEAVE_LOBBY")
        await settle()
        problems, seen = [], set()
        for p in (ana, ben):
            self.assertEqual(p.menu.unexpected, [])
            for direction, m in p.menu.log:
                seen.add(m["msgid"])
                problems += schema_problems(m, direction)
        self.assertEqual(problems, [])
        self.assertGreaterEqual(len(seen), 25)

    async def test_match_needs_the_stock_check(self):
        ana, ben, room_id = await self.pair()
        await self.fails("ERR_PARAMCHECK_FAILED", ana, "CMD_ENTRY_GAME", entry="YES", side="HOME")
        await ana.stock_check()
        await self.ok(ana, "CMD_ENTRY_GAME", entry="YES", side="HOME")
        await self.ok(ana, "CMD_LEAVE_ROOM", error_code="NOERR")
        await self.ok(ana, "CMD_JOIN_ROOM_NTL", room_id=room_id, password="")
        await self.ok(ana, "CMD_ENTRY_GAME", entry="YES", side="HOME")     # the game does not check again per room

    async def test_edited_players_watch_until_they_load_stock(self):
        ana, ben, room_id = await self.pair(max_players=3)
        await ana.stock_check()
        await self.ok(ana, "CMD_ENTRY_GAME", entry="YES", side="HOME")
        ana.player_sum = EDITED                                # a failed check ends playing, not the visit
        self.assertEqual(await ana.stock_check(), "NOERR")
        await settle()
        self.assertNotIn("side", ben.members[ana.pid])
        await self.fails("ERR_PARAMCHECK_FAILED", ana, "CMD_ENTRY_GAME", entry="YES", side="HOME")
        ana.player_sum = STOCK["player_sum"]
        self.assertEqual(await ana.stock_check(), "NOERR")
        await self.ok(ana, "CMD_ENTRY_GAME", entry="YES", side="HOME")

        cem = await self.in_lobby("cem", player_sum=EDITED)
        await self.ok(cem, "CMD_JOIN_ROOM_NTL", room_id=room_id, password="")
        await self.ok(cem, "CMD_SEND_TEXTCHAT", channel="ROOM", statement="hi", list_flg="NO", list_pid=[])
        await self.fails("ERR_PARAMCHECK_FAILED", cem, "CMD_ENTRY_GAME", entry="YES", side="AWAY")
        cem.player_sum = STOCK["player_sum"]                   # stock sums now, but edits were loaded at login
        self.assertEqual(await cem.stock_check(), "NOERR")
        await self.fails("ERR_PARAMCHECK_FAILED", cem, "CMD_ENTRY_GAME", entry="YES", side="AWAY")

    async def test_nobody_plays_without_a_standard(self):
        server = await self.boot(stock=())
        ana = await self.player("ana", server=server)
        self.assertEqual((ana.result, await ana.stock_check()), ("NOERR", "NOERR"))
        await self.ok(ana, "CMD_JOIN_LOBBY", lobby_id=1)
        await self.ok(ana, "CMD_CREATEJOIN_ROOM", name="x", max_players=2, use_original_player="NO", password="")
        await self.fails("ERR_PARAMCHECK_FAILED", ana, "CMD_ENTRY_GAME", entry="YES", side="HOME")

    async def test_new_standard_ends_playing_for_all(self):
        ana, ben, room_id = await self.pair()
        await ana.stock_check()
        await self.ok(ana, "CMD_ENTRY_GAME", entry="YES", side="HOME")
        self.server.use_stock(StockRule(CHALLENGE, ()))
        await settle()
        self.assertNotIn("side", ben.members[ana.pid])
        await self.fails("ERR_PARAMCHECK_FAILED", ana, "CMD_ENTRY_GAME", entry="YES", side="HOME")

    async def test_rooms_never_have_edited_players(self):
        for name, wish in (("ana", "YES"), ("ben", 1), ("cem", "NO")):
            player = await self.in_lobby(name)
            room = (await self.ok(player, "CMD_CREATEJOIN_ROOM", name="x", max_players=2, use_original_player=wish))["room_id"]
            rooms = (await self.ok(player, "CMD_REQWATCHL_ROOMLIST"))["list_data"]
            self.assertEqual({r["room_id"]: r["is_original_player"] for r in rooms}[room], "NO")

    async def test_team_rooms(self):
        """Everyone who is ready says AWAY there. The games agree on the sides themselves."""
        ana, ben, room_id = await self.pair(match_type="MULTI", max_players=22)
        for number, p in ((2, ana), (4, ben)):
            await p.stock_check()
            self.assertEqual((await self.ok(p, "CMD_ENTRY_GAME", entry="TRUE", side="AWAY"))["gameNum"], number)
        room = self.server.hall.rooms[room_id]
        for pid in range(10 ** 6, 10 ** 6 + 20):
            room.join(pid, "x")
            room.take_side(pid, "AWAY")
        self.assertEqual(sorted(m.game_no for m in room.members.values()), list(range(1, 23)))
        await self.fails("ERR_ROOMISFULL", await self.in_lobby("cem"), "CMD_JOIN_ROOM_NTL", room_id=room_id, password="")
        await self.fails("ERR_SERVERNOTREADY", ana, "CMD_GET_GAMERELAY")          # this server has no friend network
        await self.fails("ERR_INVALIDARG", await self.in_lobby("dan"), "CMD_CREATEJOIN_ROOM", name="x", max_players=22)

    async def test_every_other_command_needs_a_login(self):
        client = await self.client()
        handlers = {"CMD_" + n[3:].upper() for n in dir(Server) if n.startswith("do_")}
        closed = handlers - OPEN_COMMANDS
        self.assertGreater(len(closed), 15)
        for name in closed:
            self.assertEqual((await client.ask(name))["result"], "ERR_LOGIN_FAILED", name)

    async def test_room_rules(self):
        ana, ben, room_id = await self.pair(password="1234")
        cem = await self.in_lobby("cem")
        self.assertEqual(cem.rooms[room_id]["is_passwd"], "YES")
        self.assertNotIn("1234", str(cem.menu.log))
        await self.fails("ERR_PASSWDINCORRECT", cem, "CMD_JOIN_ROOM_NTL", room_id=room_id, password="1")
        await self.fails("ERR_ROOMISFULL", cem, "CMD_JOIN_ROOM_NTL", room_id=room_id, password="1234")
        await self.fails("ERR_ROOMNOTFOUND", cem, "CMD_JOIN_ROOM_NTL", room_id=99, password="")
        for bad in (99, "x", None, [1]):
            await self.fails("ERR_ROOMNOTFOUND", cem, "CMD_REQWATCHL_ROOMPLAYERLIST_NTL", room_id=bad)
        self.assertEqual((await self.ok(cem, "CMD_GET_IPANDPORT_NTL", pid=ana.pid))["pid"], ana.pid)   # asked before joining
        await self.fails("ERR_DIFFROOMUSER", cem, "CMD_GET_IPANDPORT_NTL", pid=ben.pid)                 # owners only
        await self.fails("ERR_ALREADYINROOM", ana, "CMD_CREATEJOIN_ROOM", name="x", max_players=2)
        for p in (ana, ben):
            await p.stock_check()
        await self.ok(ana, "CMD_ENTRY_GAME", entry="YES", side="HOME")
        for bad in ("", "MIDDLE", None, ["HOME"], 1):
            await self.fails("ERR_INVALIDARG", ben, "CMD_ENTRY_GAME", entry="YES", side=bad)
        for bad in ({"name": ""}, {"name": "a" * 33}, {"name": "a\nb"}, {"name": 5}, {"max_players": 99},
                    {"max_players": "2"}, {"password": "x" * 33}):
            await self.fails("ERR_INVALIDARG", cem, "CMD_CREATEJOIN_ROOM", **{"name": "ok", "max_players": 2, **bad})
        await self.ok(ana, "CMD_SET_GAMEENV", game_env={"ball_type": 300, "substitution": 255})
        for bad in ("x", {"gametime": 999}, {"ball_type": -1}, {"injury": 5}, {"exGame": "x" * 50}, {"ball_type": True}):
            await self.fails("ERR_INVALIDARG", ana, "CMD_SET_GAMEENV", game_env=bad)
        await self.fails("ERR_INVALIDARG", ana, "CMD_SEND_TEXTCHAT", channel="ROOM", statement="x" * 201)

    async def test_watching_a_room_before_joining_it(self):
        """The order the real game uses. Behind a password, addresses come with joining."""
        for password in ("", "secret"):
            ana = await self.in_lobby("cem" if password else "ana")
            address = {"host_addr": ADDRESS}
            await self.ok(ana, "CMD_SEND_IPANDPORT_NTL", **address)
            room_id = (await self.ok(ana, "CMD_CREATEJOIN_ROOM", name="x", max_players=2, password=password))["room_id"]
            ben = await self.in_lobby("dan" if password else "ben")
            await self.watch_room(ben, room_id)
            self.assertEqual("host_addr" in ben.members[ana.pid], not password)
            await self.ok(ben, "CMD_JOIN_ROOM_NTL", room_id=room_id, password=password)
            await settle()
            self.assertEqual((set(ben.members), ben.members[ana.pid]["host_addr"]), ({ana.pid, ben.pid}, ADDRESS))
            await self.ok(ben, "CMD_LEAVE_ROOM", error_code="NOERR")

    async def test_four_play_and_the_rest_spectate(self):
        ana, ben, room_id = await self.pair(max_players=5)
        others = [await self.in_lobby(n) for n in ("cem", "dan", "eve")]
        for p in others:
            await self.ok(p, "CMD_JOIN_ROOM_NTL", room_id=room_id, password="")
            await self.watch_room(p, room_id)
        everyone = [ana, ben, *others]
        for p in everyone:
            self.assertEqual(await p.stock_check(), "NOERR")
        cem, dan, eve = others
        for p, side, number in ((ana, "HOME", 1), (ben, "AWAY", 2), (cem, "HOME", 3), (dan, "AWAY", 4)):
            self.assertEqual((await self.ok(p, "CMD_ENTRY_GAME", entry="YES", side=side))["gameNum"], number)
        for side in ("HOME", "AWAY"):
            await self.fails("ERR_ENTRYISFULL", eve, "CMD_ENTRY_GAME", entry="YES", side=side)
        await self.fails("ERR_ENTRYISFULL", ana, "CMD_ENTRY_GAME", entry="YES", side="AWAY")
        await settle()
        self.assertEqual((eve.entries[-1]["entry_count"], eve.rooms[room_id]["gamer_num"]), (4, 5))
        self.assertNotIn("side", eve.members[eve.pid])                       # a spectator
        self.assertEqual(ana.members, eve.members)                           # who sees everything players see

        await self.ok(eve, "CMD_SEND_TEXTCHAT", channel="ROOM", statement="come on!", list_flg="NO", list_pid=[])
        await self.ok(ana, "CMD_LEAVE_GAME", pid=ana.pid)                    # a player and the spectator swap
        self.assertEqual((await self.ok(eve, "CMD_ENTRY_GAME", entry="YES", side="HOME"))["gameNum"], 1)
        await self.ok(dan, "CMD_ENTRY_GAME", entry="NO")
        self.assertEqual((await self.ok(cem, "CMD_ENTRY_GAME", entry="YES", side="AWAY"))["gameNum"], 4)
        self.assertEqual((await self.ok(cem, "CMD_ENTRY_GAME", entry="YES", side="AWAY"))["gameNum"], 4)
        await settle()
        self.assertEqual({m["pname"]["name"]: m.get("side") for m in dan.members.values()},
                         {"ana": None, "ben": "AWAY", "cem": "AWAY", "dan": None, "eve": "HOME"})
        self.assertEqual(dan.chat[-1]["statement"], "come on!")
        self.assertEqual([x for p in everyone for way, m in p.menu.log for x in schema_problems(m, way)], [])

    async def test_a_match_from_start_to_the_next_one(self):
        """In the order the real games send it."""
        ana, ben, room = await self.pair()
        for p in (ana, ben):
            self.assertEqual(await p.stock_check(), "NOERR")
        self.assertEqual([m["game_no"] for m in self.server.hall.rooms[room].row()["gamer"]], [-1, -1])   # 0 would mean ready
        for _ in range(2):
            for p, side in ((ana, "HOME"), (ben, "AWAY")):
                p.states.clear()
                await self.ok(p, "CMD_ENTRY_GAME", entry="TRUE", side=side)
            await self.fails("ERR_NOTROOMOWNER", ben, "CMD_SET_GAMEMEMBER")
            await self.ok(ana, "CMD_SET_GAMEMEMBER")
            await self.ok(ana, "CMD_SET_GAMEMEMBER")                       # the game sends it twice
            for p in (ana, ben):
                await self.ok(p, "CMD_CHANGE_GAMEPHASE", phase="END", gtimer=44966)
                await self.ok(p, "CMD_SEND_GAME_RESULT", home_score=1, away_score=4)
            for p in (ana, ben):
                self.assertEqual([(s["event"], s["state"]) for s in p.states], [("StateChanged", "SETENV")])
            await self.ok(ana, "CMD_LEAVE_GAME", pid=ana.pid)
            self.assertEqual(self.server.hall.rooms[room].state, "RESULTWAIT")     # ben is not back yet
            await self.ok(ana, "CMD_ENTRY_GAME", entry="TRUE", side="HOME")        # ana can't wait
            await self.ok(ben, "CMD_LEAVE_GAME", pid=ben.pid)
            await settle()
            for p in (ana, ben):        # without RESULTWAIT the games play the next match with everybody twice
                self.assertEqual([s["state"] for s in p.states], ["SETENV", "RESULTWAIT", "WAITING"])

    async def test_nobody_joins_a_running_match(self):
        ana, ben, room = await self.pair(max_players=4)
        for p, side in ((ana, "HOME"), (ben, "AWAY")):
            self.assertEqual(await p.stock_check(), "NOERR")
            await self.ok(p, "CMD_ENTRY_GAME", entry="TRUE", side=side)
        cem = await self.in_lobby("cem")
        await self.ok(ana, "CMD_SET_GAMEMEMBER")
        await self.fails("ERR_ROOMSTATNOTMATCH", cem, "CMD_JOIN_ROOM_NTL", room_id=room, password="")
        await self.ok(ana, "CMD_LEAVE_GAME", pid=ana.pid)
        await self.fails("ERR_ROOMSTATNOTMATCH", cem, "CMD_JOIN_ROOM_NTL", room_id=room, password="")
        await ben.menu.close()                                                     # never comes back
        await settle()
        await self.ok(cem, "CMD_JOIN_ROOM_NTL", room_id=room, password="")

    async def test_a_start_that_is_called_off_opens_the_room_again(self):
        ana, ben, room = await self.pair()
        for p, side in ((ana, "HOME"), (ben, "AWAY")):
            self.assertEqual(await p.stock_check(), "NOERR")
            await self.ok(p, "CMD_ENTRY_GAME", entry="TRUE", side=side)
        await self.ok(ana, "CMD_SET_GAMEMEMBER")
        for p, side in ((ana, "HOME"), (ben, "AWAY")):
            await self.ok(p, "CMD_ENTRY_GAME", entry="FALSE", side=side)
        self.assertEqual(self.server.hall.rooms[room].state, "WAITING")

    async def test_the_log_says_why_a_match_ended(self):
        ana, _, _ = await self.pair()
        logging.disable(logging.NOTSET)
        self.addCleanup(logging.disable, logging.CRITICAL)
        with self.assertLogs("pes19", "INFO") as logs:
            await self.ok(ana, "CMD_CHANGE_GAMEPHASE", phase="ENTRY", gtimer=0)
            await self.ok(ana, "CMD_SEND_ABNORMALEND", reason="DISCONN_SC", error_code="GNCX352_0x20000000" + "x" * 99)
        self.assertIn("CMD_CHANGE_GAMEPHASE phase='ENTRY' -> NOERR", logs.output[0])
        self.assertIn("reason='DISCONN_SC' error_code='GNCX352_0x20000000xxxxxxxxxxxxxxxxxxxxxx' -> NOERR", logs.output[1])

    async def test_opponent_vanishes_in_a_match(self):
        ana, ben, room = await self.pair()
        for p in (ana, ben):
            self.assertEqual(await p.stock_check(), "NOERR")
        await self.ok(ana, "CMD_ENTRY_GAME", entry="TRUE", side="HOME")
        await self.ok(ben, "CMD_ENTRY_GAME", entry="TRUE", side="AWAY")
        await self.ok(ana, "CMD_SET_GAMEMEMBER")
        await ben.menu.close()
        await settle()
        await self.ok(ana, "CMD_SEND_ABNORMALEND", reason="DISCONN_P2P")
        self.assertEqual(self.server.hall.rooms[room].state, "SETENV")
        await self.ok(ana, "CMD_LEAVE_GAME", pid=ana.pid)
        self.assertEqual(self.server.hall.rooms[room].state, "WAITING")

    async def test_crash_hands_room_over_then_closes_it(self):
        ana, ben, room_id = await self.pair()
        cem = await self.in_lobby("cem")
        await ana.menu.close()
        await settle()
        self.assertEqual(ben.members[ben.pid]["is_owner"], "YES")
        self.assertEqual(cem.rooms[room_id]["gamer_num"], 1)
        await ben.menu.close()
        await settle()
        self.assertEqual(cem.rooms, {})
        self.assertEqual(self.server.hall.rooms, {})

    async def test_log_hides_private_data(self):
        ana, ben, room_id = await self.pair(password="hunter2")
        await self.ok(ana, "CMD_SEND_IPANDPORT_NTL", host_addr=ADDRESS, ntl_nat_type=1)
        await self.ok(ana, "CMD_SEND_TEXTCHAT", channel="ROOM", statement="a secret", list_flg="NO", list_pid=[])
        text = self.log_text()
        for secret in ("hunter2", "a secret", ADDRESS["sa_data"]):
            self.assertNotIn(secret, text)
        self.assertIn("CMD_CREATEJOIN_ROOM", text)


if __name__ == "__main__":
    unittest.main()
