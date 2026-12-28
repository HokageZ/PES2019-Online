"""The party screen: what the helper tells the add-on, and what the player orders there."""
import asyncio
import mmap
import struct
import unittest

from pes19 import party
from pes19.friends import player_id
from pes19.party import INVITE, SET_RANDOM, Board, Party, tidy
from pes19.server import FRIEND_ROWS, HOST, HOST_ROW, HOST_TEAM, JOIN
from tests.helpers import settle
from tests.test_friends import FriendsCase


class Desk:
    """The add-on's side of the shared memory."""

    def __init__(self, able=3):
        self.can, self.text, self.random, self.given = able, "", False, []

    def tell(self, text, random=False):
        self.text, self.random = text, random

    def orders(self):
        given, self.given = self.given, []
        return given

    def able(self):
        return self.can

    def rows(self, what):
        return [tuple(line.split("\t")[1:]) for line in self.text.splitlines() if line.startswith(what + "\t")]


class Screen(FriendsCase):
    able = 3                      # what the guests' add-ons can do

    async def pc(self, name, edited=False):
        server = await super().pc(name, edited)
        Party(server, Desk(self.able if self.network.keys() - {server.node.address} else 3))
        return server

    async def shown(self, *parties):
        """Everyone looks: the host tells the guests, then they show it."""
        for _ in range(2):
            for one in parties:
                one.step()
            await settle()
        return [one.board for one in parties]

    async def in_a_room(self, able=3):
        self.able = able
        host, guest = await self.together()
        self.host, self.other = self.server.party, self.guest.party
        room = (await host.menu.ask("CMD_CREATEJOIN_ROOM", name="Sam's room", max_players=4))["room_id"]
        self.assertEqual((await guest.menu.ask("CMD_REQWATCHL_ROOMLIST"))["result"], "NOERR")
        self.assertEqual((await guest.menu.ask("CMD_JOIN_ROOM_NTL", room_id=room))["result"], "NOERR")
        return host, guest

    async def test_both_see_the_same_room(self):
        host, guest = await self.in_a_room()
        ours, theirs = await self.shown(self.host, self.other)
        self.assertEqual(ours.rows("room"), [("Sam's room", "1 V 1 MATCH", "2 OF 4")])
        self.assertEqual(theirs.rows("room"), ours.rows("room"))
        self.assertEqual(ours.rows("player"), [("host", "NOT READY", "amber", "", "host me"), ("guest", "NOT READY", "amber", "", "")])
        self.assertEqual(theirs.rows("player"), [("host", "NOT READY", "amber", "", "host"), ("guest", "NOT READY", "amber", "", "me")])
        self.assertIn(("TIME", "10 MINUTES"), theirs.rows("rule"))

        await guest.menu.ask("CMD_ENTRY_GAME", side="AWAY", entry="YES")
        ours, theirs = await self.shown(self.host, self.other)
        self.assertEqual([p[1] for p in ours.rows("player")], ["NOT READY", "READY"])
        self.assertEqual([p[1] for p in theirs.rows("player")], ["NOT READY", "READY"])

        await guest.menu.ask("CMD_LEAVE_ROOM")
        ours, theirs = await self.shown(self.host, self.other)
        self.assertEqual((len(ours.rows("player")), theirs.text), (1, ""))

    async def test_no_room_no_screen(self):
        self.host = self.server.party
        self.assertEqual((await self.shown(self.host))[0].text, "")
        host = await self.game(self.server)
        self.assertEqual((await self.shown(self.host))[0].text, "")
        await self.pick(host, HOST_ROW)
        self.assertEqual((await self.shown(self.host))[0].text, "")

    async def test_a_guest_of_an_older_version_keeps_the_games_own_screen(self):
        await self.in_a_room()
        self.server.party = None
        self.assertEqual((await self.shown(self.other))[0].text, "")

    async def test_the_line_to_each_guest(self):
        await self.in_a_room()
        for session in [s for s in self.server._sessions if s.friend]:
            session.link.delay = lambda: 84
        for session in [s for s in self.guest._sessions if s.remote]:
            session.remote.delay = lambda: 85
        ours, theirs = await self.shown(self.host, self.other)
        self.assertEqual([p[3] for p in ours.rows("player")], ["", "84 MS"])
        self.assertEqual([p[3] for p in theirs.rows("player")], ["85 MS", ""])

    async def test_random_selection_needs_everyone(self):
        await self.in_a_room(able=1)
        self.host.board.given = [(SET_RANDOM, 1)]
        ours, theirs = await self.shown(self.host, self.other)
        self.assertEqual(ours.rows("random"), [("off", "theirs", "Someone here needs the update")])
        self.assertEqual((ours.random, theirs.rows("random")), (False, []))

    async def test_random_selection_on_and_off(self):
        await self.in_a_room()
        self.other.board.given = [(SET_RANDOM, 1)]                   # not the guest's to choose
        ours, theirs = await self.shown(self.host, self.other)
        self.assertEqual((ours.random, theirs.random), (False, False))
        self.host.board.given = [(SET_RANDOM, 1)]
        ours, theirs = await self.shown(self.host, self.other)
        self.assertEqual((ours.rows("random")[0][:2], theirs.rows("random")[0][:2]), (("on", "yours"), ("on", "theirs")))
        self.assertEqual((ours.random, theirs.random), (True, True))
        self.host.board.given = [(SET_RANDOM, 0)]
        ours, theirs = await self.shown(self.host, self.other)
        self.assertEqual((ours.random, theirs.random), (False, False))

    async def test_random_selection_stays_as_it_is_during_a_match(self):
        await self.in_a_room()
        self.host.board.given = [(SET_RANDOM, 1)]
        await self.shown(self.host, self.other)
        room, = self.server.hall.rooms.values()
        room.state = "SETENV"                                        # both chose READY
        self.host.board.given = [(SET_RANDOM, 0)]
        late = next(s for s in self.server._sessions if s.friend)
        late.able = 0                                                # as if somebody without it came to watch
        ours, theirs = await self.shown(self.host, self.other)
        self.assertEqual((ours.random, theirs.random), (True, True))
        room.state = "WAITING"                                       # the next one is without
        ours, theirs = await self.shown(self.host, self.other)
        self.assertEqual((ours.random, theirs.random, room.random), (False, False, False))

    async def friends_without_a_room(self, team=False):
        """host sits in a room alone; guest is their friend and looks at the game's menus."""
        self.guest = await self.pc("guest")
        self.host, self.other = self.server.party, self.guest.party
        for one, two in ((self.server, self.guest), (self.guest, self.server)):
            one.friends.remember(two.node.address, two.friends.name)
        self.server.choice = lambda: HOST_TEAM if team else HOST
        host, self.player = await self.game(self.server), await self.game(self.guest)
        await self.pick(host, HOST_ROW)
        kind = {"match_type": "MULTI"} if team else {}
        self.assertEqual((await host.menu.ask("CMD_CREATEJOIN_ROOM", name="r", max_players=2, **kind))["result"], "NOERR")
        await self.server.presence.refresh()
        return host

    async def invite(self):
        self.host.step()
        self.assertEqual(self.host.board.rows("friend")[0][4], "OK: invite")
        self.host.board.given = [(INVITE, int(self.host.board.rows("friend")[0][0]))]
        await self.shown(self.host, self.other)

    async def test_an_invitation_leads_straight_to_the_friend(self):
        await self.friends_without_a_room()
        self.guest.friends.remember(b"x" * 32, "Someone else")
        await self.invite()
        self.assertEqual(self.host.board.rows("friend"), [("1", "guest", "INVITED", "green", "")])
        self.assertEqual(self.other.board.rows("news")[0][1], "HOST INVITES YOU")
        self.guest.choice = lambda: JOIN
        self.assertEqual(len(await self.names(self.player)), 1)       # the game takes a list with one row by itself
        self.assertEqual(await self.pick(self.player, FRIEND_ROWS), "NOERR")
        self.assertTrue(any(s.friend for s in self.server._sessions))
        await self.shown(self.host, self.other)
        self.assertEqual(self.host.board.rows("friend")[0][2:], ("INVITED", "green", ""))      # in the lobby, not in the room yet

    async def test_the_list_is_back_after_an_invitation(self):
        await self.friends_without_a_room()
        await self.invite()
        self.guest.choice = lambda: JOIN
        self.assertEqual([len(await self.names(self.player)) for _ in range(2)], [1, 2])

    async def test_join_opens_the_kind_of_lobby_the_invitation_is_for(self):
        await self.friends_without_a_room(team=True)
        led = []
        self.guest.join_team = led.append
        await self.invite()
        self.assertEqual(led[-1], True)

    async def test_what_came_of_an_invitation(self):
        await self.friends_without_a_room()
        self.other.clock = lambda: 0                                 # any clock will do
        name = lambda: self.host.board.rows("friend")[0]
        for change, wanted in ((lambda: setattr(self.guest, "about", lambda: {"state": "PLAYING"}), "PLAYING NOW"),
                               (lambda: self.guest.friends.forget(self.server.node.address), "REMOVED YOU"),
                               (lambda: self.network.pop(self.guest.node.address), "NO ANSWER")):
            change()
            self.host.called.clear()
            await self.invite()
            self.assertEqual((name()[2], name()[4]), (wanted, "OK: invite again"))

    async def test_an_older_version_can_not_be_invited(self):
        await self.friends_without_a_room()

        async def hang_up(channel):
            await channel.receive()
            channel.close()
        self.guest.welcome = hang_up
        await self.invite()
        self.assertEqual(self.host.board.rows("friend")[0][2], "NEEDS UPDATE")

    async def test_a_guest_invites_nobody(self):
        await self.in_a_room()
        self.guest.friends.remember(b"x" * 32, "Nina")
        await self.shown(self.host, self.other)
        number = next(int(row[0]) for row in self.other.board.rows("friend") if row[1] == "Nina")
        self.other.obey(INVITE, number)
        self.assertEqual(self.other.called, {})

    async def test_one_card_for_a_friend_who_calls_again_and_again(self):
        await self.friends_without_a_room()
        for _ in range(5):
            self.assertTrue(self.other.invited(self.server.node.address, False))
        self.assertEqual(self.other.news[1], 1)

    async def test_a_stranger_can_not_invite(self):
        await self.friends_without_a_room()
        self.guest.friends.forget(self.server.node.address, block=False)
        channel = await self.server.node.dial(self.guest.node.address)
        channel.send({"msgid": "INVITE", "name": "x", "secret": self.guest.friends.secret.hex()})
        self.assertEqual((await channel.receive())["result"], "ERR_NOTREGISTERED")       # the code alone lets them join, not call
        self.assertIsNone(self.other.news)


class FromAFriend(unittest.TestCase):
    def test_only_what_we_expect(self):
        self.assertIsNone(tidy({}))
        self.assertIsNone(tidy({"players": "all"}))
        told = tidy({"players": [{"pid": "x", "name": "A\tB\n" * 20, "ms": -5, "host": 1}, 7] * 40, "name": "r\n" * 99, "size": 10 ** 9,
                     "env": {"gametime": "long", "injury": "N" * 99, "ball_type": True}, "random": "yes"})
        self.assertEqual(len(told["players"]), 11)
        self.assertEqual(told["players"][0], {"pid": 0, "name": "ABABABABABABABA", "host": False, "side": False, "ms": 0})
        self.assertEqual((told["name"], told["size"], told["random"], told["env"]), ("r" * 32, 0, False, party.DEFAULT_ENV))

    def test_the_same_person_has_the_same_number(self):
        self.assertEqual(player_id(b"a" * 32), player_id(b"a" * 32))


class Memory(unittest.TestCase):
    """The places are those of `Shared` in addon/room.h."""

    def setUp(self):
        self.other = mmap.mmap(-1, 8192, tagname="PES19-Party-test")
        self.board = Board("test")

    def ask(self, what, which):
        count = struct.unpack_from("<i", self.other, 6144)[0]
        struct.pack_into("<ii", self.other, 6148 + 8 * (count % 8), what, which)
        struct.pack_into("<i", self.other, 6144, count + 1)

    def test_text(self):
        for text in ("room\tأحمد\n", "", "x" * 30 + "\n"):
            self.board.tell(text, bool(text))
            told, length = struct.unpack_from("<ii", self.other)
            self.assertEqual((told % 2, self.other[8:8 + length].decode()), (0, text))
            self.assertEqual(struct.unpack_from("<i", self.other, 6216)[0], bool(text))
        before = struct.unpack_from("<i", self.other)[0]
        self.board.tell("x" * 30 + "\n")
        self.assertEqual(struct.unpack_from("<i", self.other)[0], before)

    def test_too_much_text_loses_whole_lines(self):
        self.board.tell("أ" * 99 + "\n" + "friend\tأ\n" * 2000)
        length = struct.unpack_from("<i", self.other, 4)[0]
        lines = self.other[8:8 + length].decode().splitlines()
        self.assertGreater(length, 6000)
        self.assertEqual(set(lines[1:]), {"friend\tأ"})

    def test_orders(self):
        self.assertEqual(self.board.orders(), [])
        self.ask(1, 5), self.ask(2, 1)
        self.assertEqual(self.board.orders(), [(1, 5), (2, 1)])
        self.assertEqual(self.board.orders(), [])
        for n in range(12):
            self.ask(1, n)
        self.assertEqual([which for _, which in self.board.orders()], list(range(4, 12)))
        struct.pack_into("<i", self.other, 6212, 3)
        self.assertEqual(self.board.able(), 3)


class Forever(unittest.IsolatedAsyncioTestCase):
    async def test_a_mistake_does_not_end_it(self):
        class Server:
            party = None
        shows, looked = Party(Server(), Desk()), []

        def step():
            looked.append(1)
            raise ValueError
        shows.step = step
        with self.assertLogs("pes19", "ERROR"):
            task = asyncio.create_task(shows.run())
            await asyncio.sleep(0.01)
        self.assertFalse(task.done())
        task.cancel()
