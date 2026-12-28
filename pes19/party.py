"""The party screen in the game: what it shows, and what the player orders there.

The add-on draws it (addon/room.h, addon/party.h) and shares a piece of memory with us. The room is on the
host's PC, so the host tells the guests' PCs what is in it. Guests of an older host see the game's own screen.
"""
import asyncio
import logging
import mmap
import struct
import time

from . import presence
from .friends import clean_name, player_id
from .lobby import DEFAULT_ENV, TEAM, GameError

log = logging.getLogger("pes19")
TEXT, ASKED, ORDER, ABLE, RANDOM = 8, 6144, 6148, 6212, 6216      # places in the memory, see Shared in room.h
SCREEN, DRAWN_PLAYERS = 1, 2      # what an add-on can do
INVITE, SET_RANDOM = 1, 2         # what the player orders
SHOWN = 22                        # players in the largest room
NEWS_TIME = 12                    # seconds a card stays in the memory; the game shows it for a little less
INVITED = 60                      # seconds an invitation is listed at the host
VALID = 600                       # seconds an invitation leads straight to the friend
AGAIN = 20                        # seconds before the same friend can call us again
OK, BUSY = "NOERR", "ERR_ROOMSTATNOTMATCH"
COLORS = {presence.HOSTING: "green", presence.ONLINE: "green", presence.OFFLINE: "grey"}


class Board:
    """The memory shared with the add-on. It asks with numbers and reads text."""

    def __init__(self, pid):
        self._memory = mmap.mmap(-1, 8192, tagname=f"PES19-Party-{pid}")
        self._told, self._done = "", self._read(ASKED)

    def _read(self, place):
        return struct.unpack_from("<i", self._memory, place)[0]

    def tell(self, text, random=False):
        struct.pack_into("<i", self._memory, RANDOM, random)
        if text == self._told:
            return
        self._told, data = text, text.encode()
        while len(data) > ASKED - TEXT:
            data = data[:data.rstrip(b"\n").rfind(b"\n") + 1]        # whole lines only
        count = self._read(0) | 1
        struct.pack_into("<i", self._memory, 0, count)               # odd: do not read now
        struct.pack_into("<i", self._memory, 4, len(data))
        self._memory[TEXT:TEXT + len(data)] = data
        struct.pack_into("<i", self._memory, 0, count + 1)

    def orders(self):
        """[(what, which)] since the last time."""
        asked, first = self._read(ASKED), self._done
        self._done = asked
        return [struct.unpack_from("<ii", self._memory, ORDER + 8 * (n % 8)) for n in range(max(first, asked - 8), asked)]

    def able(self):
        return self._read(ABLE)


def number(value, most):
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= most else 0


def tidy(told):
    """What a host's PC told us about its room, with nothing in it that we do not expect. None: we left it."""
    players = told.get("players")
    if not isinstance(players, list) or not players:
        return None
    rows = [{"pid": number(p.get("pid"), 0xFFFFFFFF), "name": clean_name(p.get("name")), "host": p.get("host") is True,
             "side": p.get("side") is True, "ms": number(p.get("ms"), 9999)} for p in players[:SHOWN] if isinstance(p, dict)]
    env = told.get("env") if isinstance(told.get("env"), dict) else {}
    env = {k: env[k] if type(env.get(k)) is type(v) and len(str(env[k])) <= 16 else v for k, v in DEFAULT_ENV.items()}
    name = told.get("name")
    return {"name": "".join(c for c in name if c.isprintable())[:32] if isinstance(name, str) else "", "team": told.get("team") is True,
            "size": number(told.get("size"), SHOWN), "playing": told.get("playing") is True, "random": told.get("random") is True,
            "everyone": told.get("everyone") is True, "players": rows, "env": env}


def describe(room, delays, everyone):
    """A room on this PC, as its guests get to see it. No addresses, no password."""
    return {"name": room.name, "team": room.kind == TEAM, "size": room.max_players, "playing": room.state != "WAITING",
            "random": room.random, "everyone": everyone, "env": room.env,
            "players": [{"pid": m.pid, "name": m.name, "host": m.pid == room.owner, "side": bool(m.side), "ms": delays.get(m.pid) or 0}
                        for m in room.members.values()]}


def line(*parts):
    return "\t".join(str(p).replace("\t", " ").replace("\n", " ") for p in parts) + "\n"


def rules(room):
    env, on = room["env"], lambda value: "ON" if value == "YES" else "OFF"
    return [("TIME", f"{env['gametime']} MINUTES"), ("SPEED", "+2"), ("SUBSTITUTIONS", env["substitution"]),
            ("EXTRA TIME", on(env["exGame"])), ("PENALTIES", on(env["pkOnOff"])), ("INJURIES", on(env["injury"]))]


def room_lines(room, me, delay=0):
    """The room and who is in it. For a guest the line to the host is their own."""
    text = line("room", room["name"], "TEAM MATCH" if room["team"] else "1 V 1 MATCH", f"{len(room['players'])} OF {room['size']}")
    for p in room["players"]:
        if room["playing"]:
            does, color = ("PLAYING", "green") if p["side"] else ("WATCHING", "grey")
        else:
            does, color = ("READY", "green") if p["side"] else ("NOT READY", "amber")
        ms = 0 if p["pid"] == me else delay if p["host"] and delay else p["ms"]
        marks = " ".join(mark for mark, on in (("host", p["host"]), ("me", p["pid"] == me)) if on)
        text += line("player", p["name"], does, color, f"{ms} MS" if ms else "", marks)
    return text + "".join(line("rule", *rule) for rule in rules(room))


class Party:
    def __init__(self, server, board):
        self.server, self.board, self.clock = server, board, time.monotonic
        self.numbers, self._tasks = {}, set()                        # friend -> the number the add-on knows them by
        self.called = {}                                             # friend -> (when, what came of it), for the host's list
        self.news, self._count, self._heard = None, 0, {}
        self.invitation = None                                       # (friend, when, is it a team room), the newest one
        server.party = self

    # --- the room ---------------------------------------------------------

    def _mine(self):
        return next((s for s in self.server._sessions if s.role == "menu" and not s.friend and s.user), None)

    def _delay(self, session):
        channel = session.remote or session.friend and session.link
        return channel.delay() if channel and hasattr(channel, "delay") else 0

    def _everyone(self, room):
        """Can all games in this room draw players?"""
        able = [s.able if s.friend else self.board.able() for s in self.server._in_room(room)]
        return all(a & DRAWN_PLAYERS for a in able)

    def tell_guests(self):
        """Each guest's PC, whenever something changed."""
        for room in self.server.hall.rooms.values():
            if room.random and room.state == "WAITING" and not self._everyone(room):
                room.random = False                                  # both games or none; and never in the middle of a match
        for session in [s for s in self.server._sessions if s.friend]:
            room = session.room
            now = describe(room, {s.pid: self._delay(s) for s in self.server._in_room(room)}, self._everyone(room)) if room else None
            if now != session.told and (now or session.told):
                session.link.send({"msgid": "PARTY", **(now or {})})
            session.told = now

    def text(self):
        """Everything for the add-on, and whether the next match is one with drawn players."""
        mine, text, random = self._mine(), "", False
        room = None
        if mine and mine.room:
            room = describe(mine.room, {s.pid: self._delay(s) for s in self.server._in_room(mine.room)}, self._everyone(mine.room))
        elif mine and mine.remote:
            room = self.server.theirs
        if room:
            hosting = mine.room is not None and mine.room.owner == mine.pid
            random = room["random"] and (room["everyone"] or room["playing"])
            text = room_lines(room, mine.pid, 0 if hosting else self._delay(mine))
            if self.board.able() & DRAWN_PLAYERS and not room["team"]:
                words = "Both draw from four strong squads" if room["everyone"] else "Someone here needs the update"
                text += line("random", "on" if random else "off", "yours" if hosting and room["everyone"] else "theirs", words)
            text += self._friends(room, hosting)
        if self.news and self.clock() - self.news[0] < NEWS_TIME and self.server.about()["state"] != presence.PLAYING:
            text += line("news", *self.news[1:])
        return text, random

    def _friends(self, room, hosting):
        here, text = {p["pid"] for p in room["players"]}, ""
        for friend, name, at in self.server.presence.listed():
            key = self.numbers.setdefault(friend, len(self.numbers) + 1)
            state, color, act = at.state, COLORS.get(at.state, "amber"), ""
            when, came = self.called.get(friend, (float("-inf"), ""))
            if player_id(friend) in here:
                state, color = "IN THIS ROOM", "blue"
            elif self.clock() - when < INVITED and came:
                state = came
                act = "" if came == "INVITED" else "OK: invite again"
            elif color == "green":
                act = "OK: invite" if hosting else "Only the host can invite"
            text += line("friend", key, name, state, color, act)
        return text

    # --- what the player orders ------------------------------------------

    def obey(self, what, which):
        mine = self._mine()
        room = mine.room if mine and mine.room and mine.room.owner == mine.pid else None
        if room is None or room.state != "WAITING":
            return
        if what == SET_RANDOM and not room.kind and self._everyone(room):
            room.random = bool(which)
            log.info("random selection: %s", "on" if which else "off")
        elif what == INVITE:
            friend = next((f for f, key in self.numbers.items() if key == which and f in self.server.friends.known), None)
            if friend and self.called.get(friend, (0, ""))[1] != "INVITING":
                self.called[friend] = self.clock(), "INVITING"
                self._tasks.add(task := asyncio.create_task(self._invite(friend, bool(room.kind))))
                task.add_done_callback(self._tasks.discard)

    async def _invite(self, friend, team):
        server, came = self.server, "NO ANSWER"
        try:
            async with asyncio.timeout(15):
                channel = await server.node.dial(friend)
                try:
                    channel.send({"msgid": "INVITE", "name": server.friends.name, "secret": server.friends.secret_of(friend).hex(),
                                  "team": team, "rules": server.presence.rules})
                    reply = await channel.receive()
                finally:
                    channel.close()
            result = reply.get("result") if reply else None          # an older version hangs up without a word
            came = {OK: "INVITED", BUSY: "PLAYING NOW", "ERR_NOTREGISTERED": "REMOVED YOU"}.get(result, presence.OLDER)
        except (ConnectionError, TimeoutError, GameError):
            pass
        log.info("invitation: %s", came)
        self.called[friend] = self.clock(), came

    # --- what friends tell us --------------------------------------------

    def invited(self, friend, team):
        """A friend wants us in their room. False if we are in the middle of something."""
        if self.server.about()["state"] == presence.PLAYING:
            return False
        now = self.clock()
        self.invitation = friend, now, team
        self.server.presence.states[friend] = presence.State(presence.HOSTING, team=team)
        self.server.lead_join()
        if now - self._heard.get(friend, float("-inf")) >= AGAIN:
            self._heard[friend] = now
            self.tell(f"{self.server.friends.known.get(friend, 'A friend').upper()} INVITES YOU", "Choose Online, then Join. Their room is waiting for you.")
        return True

    def tell(self, title, text):
        self._count += 1
        self.news = self.clock(), self._count, title, text

    def inviting(self):
        """The friend whose invitation still counts, and whether it is to a team room."""
        if self.invitation and self.clock() - self.invitation[1] < VALID:
            return self.invitation[0], self.invitation[2]
        return None, False

    def step(self):
        for what, which in self.board.orders():
            self.obey(what, which)
        self.tell_guests()
        self.board.tell(*self.text())

    async def run(self):
        while True:
            try:
                self.step()
            except Exception:                                        # the screen is not worth the match
                log.exception("party screen")
                await asyncio.sleep(5)
            await asyncio.sleep(0.15)
