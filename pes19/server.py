"""Gate, account and menu servers for PES 2019: login, lobbies and rooms."""
import asyncio
import itertools
import json
import logging
import os
import time
import base64
from dataclasses import dataclass, field

from . import mpack, ncl
from .friends import player_id, read_code
from .lobby import ADDRESS_FIELDS, TEAM, GameError, Hall, address, text
from . import party, presence
from .local import PAGES, PAGES_PORT
from .relay import Door, Relay, Twice
from .stock import StockRule
from .windows import country
from .tunnel import HEAD, HERE, RELAY, Tunnel, port_of

log = logging.getLogger("pes19")

OK = "NOERR"
DIFFERENT = "ERR_DIFFVERSION"      # between PCs only: matches run differently in the other's version
OTHER = "ERR_DIFFLOBBY"           # between PCs only: the friend's game is in the other kind of lobby
NOT_STOCK = "ERR_PARAMCHECK_FAILED"
# All that works before login. Everything else is refused, so a feature added
# later cannot forget to ask who is there.
OPEN_COMMANDS = {
    "CMD_GET_URLLIST", "CMD_GET_SVRVERSION", "CMD_GET_EULA_NATION_CODE", "CMD_GET_EULA_NATION_LIST",
    "CMD_GET_GLOBALINFOTITLELIST", "CMD_SEND_PSID",
    "CMD_GET_SVRLIST", "CMD_GET_SVRTIME", "CMD_GET_SERVER_ENV", "CMD_GET_CHALLENGECODE",
    "CMD_LOGIN", "CMD_CHECK_CHEAT", "CMD_GET_PLAYERLIST", "CMD_SET_CURRENTPLAYER",
    "CMD_JOIN_ONLINE_MODE", "CMD_LEAVE_ONLINE_MODE", "CMD_SEND_HEARTBEAT", "CMD_SEND_ALIVE",
    "CMD_DISCONNECT",
}
QUIET = {"CMD_SEND_HEARTBEAT", "CMD_SEND_ALIVE"}       # every few seconds: not worth a line in the log
# Things this server does not have. The game asks for all of them on its way to
# the menu and into the lobby, and is content with "nothing".
NOTHING = {
    "CMD_SEND_LOG": {},
    "CMD_CHECK_STRING": {},                       # is this room name decent?
    "CMD_GET_MAINTENANCE_INFO": {"maintenance_warn": "", "maintenance_time": 0},
    "CMD_SET_LANGUAGE": {},
    "CMD_GET_GP_ACHIEVEMENT": {"all_gp": 0, "all_achievement_bit_array": 0, "pes_point": 0},
    "CMD_SET_GP_ACHIEVEMENT": {"all_gp": 0, "all_achievement_bit_array": 0},
    "CMD_GET_STORE_PRODUCT_LIST": {"product_list": [], "product_list_num": 0},
    "CMD_GET_STORE_TRANSACTION_STATE": {
        "state": "", "product_id": 0, "use_num": 0, "possession_num": 0, "live_transaction_id": "",
        "transaction_id": 0, "used_present_product_id_list": 0, "used_present_product_id_list_num": 0,
        "steam_order_id": 0},
    "CMD_GET_GAME_TEAM_LIST": {"team_list": [], "team_list_num": 0},
    "CMD_GET_MATCH_ANALYZE_ENV": {"posession": 0, "passtype": 0, "deffence": 0, "match_up": 0, "favorite_play": 0,
                                  "favorite_play_rate": 0},
    "CMD_GET_MANNER_WARN": {"warn_kind": ""},
    "CMD_GET_PRIVATEINFOTITLELIST": {"announce_info_list": [], "annnounce_info_list_num": 0},
    "CMD_GET_DMM_NOTIFICATION": {"info_list": [], "info_list_num": 0},
    "CMD_GET_IS_JOIN_COOP_ROOM": {"is_join_coop_room": ""},
    "CMD_GET_GAMERELAY_QUALITYCHECKLIST": {"quality_check_data_list": []},
    "CMD_SET_GAMERELAY_ERROR": {},
    "CMD_GET_POSITION_RATING": {"pos_rating_list": [], "total_position_rating": 0, "total_position_match_num": 0},
    "CMD_GET_ROOM_BESTPLAYER": {"position_best_player": []},
    # around a match; the games agree on everything between themselves
    "CMD_GET_PLAYER_PARAMETERLIST": {"param_playerlist": ""},      # "" = play with what the game has
    **dict.fromkeys((
        "CMD_GET_MATCHID", "CMD_SEND_MATCH_TEAM_INFO", "CMD_SET_GAMEMEMBERENV", "CMD_SET_GAMETEAM", "CMD_SET_GAMEPLAN",
        "CMD_DECIDE_TEAM_SELECT", "CMD_UPDATE_TEAM_SELECT", "CMD_CHANGE_GAMEPHASE", "CMD_CHANGE_PK_ORDER",
        "CMD_ADD_SCORE", "CMD_ADD_FOUL", "CMD_SET_GAMEPLAYER_PLAYTIME", "CMD_SEND_STATS_DATA", "CMD_SEND_MATCH_ANALYZE",
        "CMD_SEND_GAME_RESULT", "CMD_SEND_ABNORMALEND", "CMD_REQ_GAMEADDPOINT"), {}),
}
# What a game says about the course of a match and why it ended. Goes into the log: it is all there is after a crash.
TELLING = "phase", "reason", "gameend_reason", "error_code"
# What a friend's game may ask of this PC, and what this PC may be told by a friend's.
CATCH_UP = 0.3, 1.5, 4      # seconds after a game says it is connected; it may need a moment to listen
SHARED = {
    "CMD_GET_LOBBYINFO", "CMD_GET_BLOCKLIST", "CMD_JOIN_BLOCK", "CMD_LEAVE_BLOCK", "CMD_REQWATCHL_ROOMLIST",
    "CMD_CREATEJOIN_ROOM", "CMD_JOIN_ROOM_NTL", "CMD_REQWATCHL_ROOMPLAYERLIST_NTL", "CMD_LEAVE_ROOM",
    "CMD_SET_ROOM_OPTION", "CMD_SET_GAMEENV", "CMD_ENTRY_GAME", "CMD_LEAVE_GAME", "CMD_CHECK_CHEAT",
    "CMD_SEND_IPANDPORT_NTL", "CMD_GET_IPANDPORT_NTL", "CMD_SEND_TEXTCHAT", "CMD_SEND_SYSTEM_NOTICE", "CMD_SEND_NOTICE",
    # in a team room
    "CMD_GET_GAMERELAY", "CMD_SET_GAMERELAY_ERROR", "CMD_GET_ENTRY_GAME", "CMD_GET_ROOM_BESTPLAYER", "CMD_GET_POSITION_RATING",
}
PUSHED = {"CMD_WATCH_ENTRY_GAME", "CMD_WATCH_ROOMSTATE", "CMD_WATCH_DECIDE_GAMEENV", "CMD_WATCH_TEXTCHAT",
          "CMD_WATCH_SYSTEM_NOTICE", "CMD_WATCH_NOTICE"}
# The game's Online page has three cards (addon/menu.h): host a match of two, host a team match, join.
# All open its lobby list, and these are the rows in it. A list with one row is never shown: the game
# takes that row. The game has two kinds of lobby, and Join has to lead to the one the friend is in.
HOST, JOIN, HOST_TEAM, JOIN_TEAM = 1, 2, 3, 4
HOST_ROW, RESTART_ROW, WHY_ROW, FRIEND_ROWS, CODE_ROW, SHARE_ROW = 1, 3, 4, 10, 1000, 1001     # the game sorts by this number
FIRST_NAME, HOST_NAME, SHARE_NAME = "HOST: COPY MY FRIEND CODE", "HOST A MATCH", "+ NEW FRIEND: COPY MY CODE"
CODE_NAME, RESTART_NAME, WHY_NAME = "+ ADD FRIEND: COPIED CODE", "RESTART WITH NORMAL PLAYERS", "WHY? ABOUT MY EDITED PLAYERS"


def lobby_name(name, state=""):
    """The game shows nothing at all for a name over 32 bytes, and an Arabic letter takes two."""
    state = f" - {state}" if state else ""
    return name.encode()[:32 - len(state)].decode(errors="ignore").rstrip() + state


def notice(title, sentence):
    """The lobby's news, a box with OK that the game shows on the way in. The only place for a text of ours."""
    return {"has_info": "YES", "title": title, "sentence_info": sentence, "sentence_intro": ""}


COPIED = notice("YOUR FRIEND CODE IS COPIED", "Paste it to your friend in any chat. They need it only once. "
                "Then create a match room and wait for them.")
HOSTING = notice("YOUR FRIENDS CAN JOIN YOU NOW", "Create a match room and wait. Friends choose Join and find you in their list, "
                 "without a code.")
NOT_COPIED = notice("YOUR CODE WAS NOT COPIED", "Another program is using the clipboard. Go back and try again.")
NO_CODE = notice("NO FRIEND CODE COPIED", "Copy the code your friend sent you. Then go back and choose Join again.")
OWN_CODE = notice("THAT IS YOUR OWN CODE", "Copy the code your friend sent you. Then go back and choose Join again.")
AWAY = notice("YOUR FRIEND IS OFFLINE", "They are saved in your list. When they have started the game and chosen Host, go back and "
              "choose Join again.")
NOT_HOSTING = notice("YOUR FRIEND IS NOT HOSTING YET", "They are online. Ask them to choose Host. Then go back and choose Join again.")
OTHER_KIND = notice("YOUR FRIEND IS READY FOR YOU", "They host the other kind of match. Go back to the Online page and choose Join "
                    "once more: now it leads to them.")
FRIEND_OLD = notice("YOUR FRIEND NEEDS THE UPDATE", "You have a newer version of PES 2019 Online than they do. Ask them to close the game "
                    "for a minute and start it again. If that does not help, they install it by hand.")
WE_ARE_OLD = notice("YOU NEED THE UPDATE", "Your friend has a newer version of PES 2019 Online. Close the game and install it: "
                    "github.com/HokageZ/pes2019-online")
UPDATE_LOADS = notice("YOU NEED THE UPDATE", "Your friend has a newer version of PES 2019 Online. Yours is loading now. Close the game, "
                      "wait a few minutes and start it again.")
UPDATE_READY = notice("YOUR UPDATE IS READY", "Your friend has a newer version of PES 2019 Online. Close the game, wait half a minute and "
                      "start it again: then you have it too.")
OLD_CODE = notice("THIS CODE IS NOT VALID ANY MORE", "Ask your friend for a new one. They find it behind Host.")
FULL = notice("YOUR FRIEND'S LOBBY IS FULL", "Go back and try again later.")
IN_MATCH = notice("YOUR FRIEND IS IN A MATCH", "Nobody can join while it runs. When it is over, go back and choose Join again.")
EDITED = notice("YOU HAVE EDITED PLAYERS", "Online everyone plays with the normal players. Go back and choose Restart: the game opens again "
                "without your edits. They are kept safe and return when you close the game.")
ROOM_LIST, PLAYER_LIST = "CMD_REQWATCHL_ROOMLIST", "CMD_REQWATCHL_ROOMPLAYERLIST_NTL"
MAX_BACKLOG = 1 << 20             # bytes a client may leave unread before we drop it
# Kept out of messages.jsonl: credentials, private chat and players' IP addresses.
SECRET_FIELDS = {"hash", "ticket", "registration_code", "password", "statement", "sa_data", "xnaddr",
                 "psid_low", "psid_high", "xb1_device_id", "pairwise_id"}

DEFAULTS = {
    "listen": "127.0.0.1",
    "public_address": "127.0.0.1",
    "gate_port": 10000,
    "account_port": 10001,
    "menu_port": 10002,
    "allowed_users": [],
    "allow_unknown_users": False,
    "allow_local": False,          # let in whoever plays on the PC that runs the server
    "idle_timeout": 300,
    "lobbies": ["Friends Lobby"],
    "max_connections": 64,
}


def redact(value, key=""):
    if key in SECRET_FIELDS:
        return "<hidden>"
    if isinstance(value, dict):
        return {str(k): redact(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value.hex() if isinstance(value, bytes) else value


def private(value):
    """A message without the addresses in it."""
    if isinstance(value, list):
        return [private(v) for v in value]
    return {k: private(v) for k, v in value.items() if k not in ADDRESS_FIELDS} if isinstance(value, dict) else value


class GameLink:
    """The connection to a game on this PC."""

    def __init__(self, writer):
        self.writer, self.encrypted = writer, False
        self._sequence = itertools.count(1)

    def send(self, message):
        if self.writer.is_closing():
            return
        if self.writer.transport.get_write_buffer_size() > MAX_BACKLOG:
            log.warning("a game stopped reading; dropped")
            self.writer.close()
            return
        for packet in ncl.encode_message(mpack.pack(message), lambda: next(self._sequence), self.encrypted):
            self.writer.write(packet)

    def close(self):
        self.writer.close()


@dataclass(eq=False)
class Session:
    role: str
    peer: str
    link: object = None           # GameLink, or the net.Channel of a friend's PC
    port: str = ""                # where this session reached us
    friend: bytes = b""           # set for a friend's game that plays on this PC
    remote: object = None         # net.Channel to the friend's PC this game plays on
    rows: dict = field(default_factory=dict)       # lobby list row -> friend
    notice: dict | None = None    # what the lobby tells this player on the way in
    user: str = ""
    pid: int = 0
    hashes: tuple = (None, None)  # fingerprint of the players the game had loaded at login
    sums: tuple = (None, None)    # the same, unsalted: comes on the way into the lobbies
    place: tuple = ()             # (lobby id, block id)
    room: object = None
    address: dict = field(default_factory=dict)
    lists: dict = field(default_factory=dict)      # subscribed list -> rqid
    twice: Twice = field(default_factory=Twice)    # this game's packets for a relay on another PC
    able: int = 0                 # what a friend's add-on can do, see party.py
    told: dict | None = None      # what a friend's PC knows about the room it is in, see party.py


class Server:
    def __init__(self, config, stock, data_dir=".", friends=None, node=None, clipboard=None, clean=None):
        """With friends (friends.Friends, net.Node, clipboard) this serves only the game on this PC,
        and friends' games over the friend network. clean() tells whether the game on this PC was
        started without edited players, so that its players can be the standard for everyone."""
        self.config = {**DEFAULTS, **config}
        self.stock = stock
        self.data_dir = data_dir
        self.friends, self.node, self.clipboard, self.clean = friends, node, clipboard, clean
        self.pages_port = PAGES_PORT
        self.updater = None            # update.Updater, if this PC installs new versions by itself
        self.choice = lambda: 0        # HOST, JOIN...: the card pressed last on this PC, 0 if unknown
        self.on_line = lambda told: None          # how good the line to a friend is during a match, see steady.py
        self.join_team = lambda team: None        # tells the game which kind of lobby Join has to open
        self.party = None              # party.Party, if the add-on shows its own room screen
        self.theirs = None             # the friend's room the game on this PC is in, as told by their PC
        self.restart = None            # restart() starts the game again without edited players
        self.tunnel = Tunnel(self._carry)
        self.door = Door(self._to_relay)
        self.relays = {}               # team room -> its relay, on the host's PC
        self.ports = {}
        self._servers, self._tasks = [], set()
        self._sessions = set()
        self._pids = {}
        self._outbox = []
        self.presence = presence.Presence(friends, lambda *call: self.node.dial(*call), self._friend_changed) if friends else None
        self.hall = Hall(self.config["lobbies"])
        self.on_change = lambda: None  # called when anything below may have changed
        self.waiting = {}              # refused names -> address, for the host to allow
        self.candidate = None          # unapproved fingerprint of the game on this PC

    async def start(self):
        for role in ("gate", "account", "menu"):
            server = await asyncio.start_server(
                lambda r, w, role=role: self._client(role, r, w),
                self.config["listen"], self.config[f"{role}_port"])
            self._servers.append(server)
            self.ports[role] = server.sockets[0].getsockname()[1]
            log.info("%s server on %s:%d", role, self.config["listen"], self.ports[role])
        if self.friends:
            await self.door.open(self.config["listen"])

    async def stop(self):
        for server in self._servers:
            server.close()
        for session in list(self._sessions):
            session.link.close()
        if self.presence:
            self.presence.stop()
        self.tunnel.forget()
        self.door.close()
        for room in list(self.relays):
            self.relays.pop(room).close()
        await asyncio.gather(*(s.wait_closed() for s in self._servers))

    async def _client(self, role, reader, writer):
        peer = "%s:%s" % writer.get_extra_info("peername")[:2]
        if len(self._sessions) >= self.config["max_connections"]:
            log.warning("%s refused: too many connections", peer)
            writer.close()
            return
        session, decoder = Session(role, peer, GameLink(writer), writer.get_extra_info("sockname")[0]), ncl.Decoder()
        self._sessions.add(session)
        log.info("%s connected to %s", peer, role)
        try:
            while data := await asyncio.wait_for(reader.read(4096), self.config["idle_timeout"]):
                for raw, session.link.encrypted in decoder.feed(data):
                    message = mpack.unpack(raw)
                    if session.remote and isinstance(message, dict) and message.get("msgid") in SHARED:
                        self._record(session, message)
                        if message["msgid"] == "CMD_SEND_IPANDPORT_NTL":
                            self._moved(session, message)
                        session.remote.send(private(message))          # the answer comes in _from_friend
                        continue
                    self._send(session, await self._answer(session, message))
                    self._flush()
                    await writer.drain()
        except (ncl.ProtocolError, mpack.MsgpackError) as e:
            log.warning("%s dropped: %s", peer, e)
        except (asyncio.TimeoutError, ConnectionError) as e:
            log.info("%s gone: %s", peer, type(e).__name__)
        finally:
            self._sessions.discard(session)
            self._leave_lobby(session)
            self.on_change()
            self._flush()
            writer.close()
            log.info("%s disconnected", peer)

    def online(self):
        return sorted({s.user for s in self._sessions if s.user and s.role == "menu"})

    def edited(self):
        """Who is online without the stock players loaded: they can watch, not play."""
        return sorted({s.user for s in self._sessions if s.user and s.role == "menu" and not self._is_stock(s)})

    def _is_stock(self, session):
        return self.stock.login_ok(*session.hashes)

    def _may_play(self, session):
        return self._is_stock(session) and self.stock.sums_ok(*session.sums)

    def use_stock(self, stock):
        """Change the standard. Everyone stays, but only who meets it goes on playing."""
        self.stock, self.candidate = stock, None
        for session in self._sessions:
            if not self._may_play(session):
                self._not_playing(session)
        self._flush()

    def _not_playing(self, session):
        if session.room and session.room.members[session.pid].side:
            session.room.drop_side(session.pid)
            self._member_changed(session.room, session.pid)

    def kick(self, user=None):
        """Drop one player, or everyone."""
        for session in self._sessions:
            if user is None or session.user == user:
                session.user = ""
                session.link.close()

    def _push(self, session, name, fields, rqid=0):
        """Queue an unrequested message; it goes out after the current reply."""
        self._outbox.append((session, {"msgid": name, "rqid": rqid, "result": OK, **fields}))

    def _flush(self):
        outbox, self._outbox = self._outbox, []
        for session, message in outbox:
            self._send(session, message)

    def _send(self, session, message):
        """Real addresses stay on the PC they belong to: games get stand-ins for each other."""
        if self.friends:
            message = private(message) if session.friend else self._stand_ins(session, message)
        session.link.send(message)

    def _stand_ins(self, session, value):
        if isinstance(value, list):
            return [self._stand_ins(session, v) for v in value]
        if not isinstance(value, dict):
            return value
        value = {k: self._stand_ins(session, v) for k, v in value.items()}
        if "pid" in value and "ntl_nat_type" in value:
            value.update(session.address if value["pid"] == session.pid else self.tunnel.address(value["pid"]))
        if "gamerelay_index" in value and "ip_addr" in value:
            value["ip_addr"], value["port"] = self.door.place
        return value

    # --- friends --------------------------------------------------------

    def about(self):
        """What friends may know about us."""
        room = next((s.room for s in self._sessions if s.room and not s.friend), None)
        away = any(s.remote for s in self._sessions)
        state = presence.PLAYING if away or room and room.playing() else presence.HOSTING if self._hosting() else presence.ONLINE
        return {"state": state, "players": len(room.members) if room else 0, "size": room.max_players if room else 0,
                "team": state != presence.ONLINE and self.choice() == HOST_TEAM, "rules": self.presence.rules}

    def _friend_changed(self):
        self.lead_join()

    def lead_join(self):
        """Tell the game which kind of lobby the Join card opens: the one of who invited us, or of who is hosting."""
        friend, team = self.party.inviting() if self.party else (None, False)
        self.join_team(team if friend else self.presence.join_team())

    def _hosting(self):
        return any(s.place and not s.friend and not s.remote for s in self._sessions)

    def _in_match(self):
        return any(s.room and s.room.state != "WAITING" for s in self._sessions if not s.friend)

    def _moved(self, session, message):
        """The game on this PC opened a port for direct traffic."""
        session.address = address(message)
        if self.friends and not session.friend:
            self.tunnel.me, self.tunnel.game = session.pid, (HERE, port_of(session.address.get("host_addr")))

    def _carry(self, packet, sender=None):
        """Bring a packet between two games one step further. A friend can only speak for themself."""
        source, target = HEAD.unpack_from(packet) if len(packet) >= HEAD.size else (0, 0)
        if sender and source != sender.pid:
            return
        if sender and target == RELAY:
            if relay := self._relay(sender):
                for one in sender.twice.unpack(packet[HEAD.size:]):
                    relay.received(sender.pid, one, lambda answer: sender.link.send_packet(HEAD.pack(RELAY, sender.pid) + answer))
            return
        for session in self._sessions:
            if session.remote and not sender:                  # we play at a friend's: they know the way
                session.remote.send_packet(packet)
            elif session.pid == target and session.role == "menu" and session.place:
                session.link.send_packet(packet) if session.friend else self.tunnel.received(packet)

    # Team matches go through a relay on the host's PC, see relay.py.

    def _relay(self, session):
        room = session.room
        return self.relays.setdefault(room.id, Relay()) if room and room.kind == TEAM else None

    def _to_relay(self, packet):
        """From the game on this PC. The room may be here or at a friend's."""
        for session in [s for s in self._sessions if not s.friend]:
            if session.remote:
                session.remote.send_packet(HEAD.pack(session.pid, RELAY) + session.twice.pack(packet))
            elif relay := self._relay(session):
                relay.received(session.pid, packet, self.door.deliver)

    def _from_host(self, packet):
        """For the game on this PC, from the friend whose room it is in."""
        if packet[:4] == bytes(4):
            self.door.deliver(packet[HEAD.size:])
        else:
            self.tunnel.received(packet)

    async def welcome(self, channel):
        """A friend's PC called: serve its game like one of ours until the line closes."""
        try:
            hello = await asyncio.wait_for(channel.receive(), 10)
        except asyncio.TimeoutError:
            hello = None
        if not hello or hello.get("msgid") not in ("HELLO", "STATUS", "INVITE"):
            return channel.close()
        try:
            secret = bytes.fromhex(hello.get("secret", ""))
        except (TypeError, ValueError):
            secret = b""
        if hello["msgid"] == "STATUS":
            known = self.friends.admits(channel.peer, secret)
            if known:
                self.friends.remember(channel.peer, hello.get("name"))
            channel.send({"msgid": "STATUS", "result": OK, "name": self.friends.name, **self.about()} if known else
                         {"msgid": "STATUS", "result": "ERR_NOTREGISTERED"})
            return channel.close()
        if hello["msgid"] == "INVITE":
            known = self.party and channel.peer in self.friends.known and self.friends.admits(channel.peer, secret)
            channel.send({"msgid": "INVITE", "result": "ERR_NOTREGISTERED" if not known else
                          OK if self.party.invited(channel.peer, hello.get("team") is True) else party.BUSY})
            return channel.close()
        result = "ERR_NOTREGISTERED" if not self.friends.admits(channel.peer, secret) else \
            DIFFERENT if self.presence.version(hello) else \
            "ERR_LOBBYNOTFOUND" if not self._hosting() else \
            "ERR_ROOMSTATNOTMATCH" if self._in_match() else \
            OTHER if (hello.get("team") is True) != self.about()["team"] else \
            "ERR_LOBBYUSERMAX" if len(self._sessions) >= self.config["max_connections"] else OK
        log.info("a friend's PC called -> %s", result)
        if result != OK:
            channel.send({"msgid": "HELLO", "result": result, "team": self.about()["team"], "rules": self.presence.rules})
            return channel.close()
        channel.steady.on = hello.get("copies") is True
        for old in [s for s in self._sessions if s.friend == channel.peer]:
            self._drop(old)
        self.friends.remember(channel.peer, hello.get("name"))
        session = Session("menu", "friend", channel, friend=channel.peer, user=self.friends.known.get(channel.peer, "Friend"),
                          pid=player_id(channel.peer), hashes=(hello.get("player_hash"), hello.get("entry_hash")),
                          sums=(hello.get("param_check_sum"), hello.get("entry_check_sum")),
                          address=address(hello), place=(HOST_ROW, self.hall.blocks[0]), able=party.number(hello.get("able"), 0xFFFF))
        self._sessions.add(session)
        channel.on_packet = lambda packet: self._carry(packet, session)
        channel.on_report = lambda told: self.on_line(told)
        channel.send({"msgid": "HELLO", "result": OK, "name": self.friends.name, "rules": self.presence.rules, "copies": True})
        self.on_change()
        try:
            while (message := await channel.receive()) is not None:
                if message.get("msgid") not in SHARED:
                    log.warning("a friend's PC sent %s, which is not allowed", str(message.get("msgid"))[:40])
                    break
                self._send(session, self.handle(session, message))
                self._flush()
        except ncl.ProtocolError as error:
            log.warning("a friend's PC: %s", error)
        finally:
            self._drop(session)

    def _drop(self, session):
        if session in self._sessions:
            self._sessions.discard(session)
            self._leave_lobby(session)
            session.link.close()
            self.tunnel.forget(session.pid)
            self._flush()
            self.on_change()

    def _enter_own(self, session, news):
        session.place, session.notice = (HOST_ROW, self.hall.blocks[0]), news

    async def _call(self, session, friend, secret):
        """Take this game to a friend's PC, or tell the player why not. An error would only show a number."""
        try:
            await self._reach(session, friend, secret)
        except GameError as error:
            log.info("could not join: %s", error)
            if str(error) == "ERR_NOTREGISTERED":              # a wrong code, or they removed us
                self.friends.forget(friend, block=False)
            self._enter_own(session, self._we_are_old() if str(error) == presence.NEWER else {
                "ERR_NOTREGISTERED": OLD_CODE, "ERR_LOBBYUSERMAX": FULL, presence.OLDER: FRIEND_OLD,
                "ERR_LOBBYNOTFOUND": NOT_HOSTING, "ERR_ROOMSTATNOTMATCH": IN_MATCH, OTHER: OTHER_KIND}.get(str(error), AWAY))

    def _we_are_old(self):
        if not self.updater:
            return WE_ARE_OLD
        self.updater.look()
        return UPDATE_READY if self.updater.ready else UPDATE_LOADS

    def _save_copied(self):
        """A friend's code on the clipboard is saved as soon as the friends list opens. The friend, if they are new."""
        friend, secret = read_code(self.clipboard.paste()) or (None, b"")
        return friend if friend and friend != self.node.address and self.friends.add(friend, secret) else None

    async def _friends_list(self, session):
        """The rows behind Join: everyone in the list with what they are doing, and a way to add one more."""
        new = self._save_copied()
        await self.presence.refresh(4)
        listed, more = self.presence.listed(), [self._row(CODE_ROW, CODE_NAME)]
        straight = new if new and self.presence.of(new).state == presence.HOSTING else None
        if not new and self.party:                            # to who invited us, but only once: then the list is back
            friend, _ = self.party.inviting()
            self.party.invitation = None
            if friend in self.friends.known and self.presence.of(friend).state in (presence.HOSTING, presence.PLAYING):
                straight = friend
        if straight:
            listed, more = [row for row in listed if row[0] == straight], []          # one row: the game goes straight in
        return self._rows(self._friend_rows(session, listed) + more)

    async def _host_list(self, session):
        """The rows behind Host: host, who is there to play with, and the code for someone new."""
        await self.presence.refresh(2, presence.AGAIN)
        return self._rows([self._row(HOST_ROW, HOST_NAME), *self._friend_rows(session, self.presence.listed()),
                           self._row(SHARE_ROW, SHARE_NAME)])

    def _friend_rows(self, session, listed):
        session.rows = {FRIEND_ROWS + i: friend for i, (friend, _, _) in enumerate(listed)}
        return [self._row(FRIEND_ROWS + i, lobby_name(name, at.state + (" TEAM" if at.team else "")), at.players, at.size or 2)
                for i, (_, name, at) in enumerate(listed)]

    def _host_for(self, friend):
        """The news for who hosts by choosing a friend."""
        name, state = self.friends.known.get(friend, "Your friend"), self.presence.of(friend).state
        if state in (presence.OLDER, presence.NEWER):
            return FRIEND_OLD if state == presence.OLDER else self._we_are_old()
        if state == presence.HOSTING:
            return notice("YOUR FRIEND IS HOSTING TOO", f"To play in {name}'s match, go back to the Online page and choose Join. "
                          f"Or stay here, and {name} chooses Join.")
        if state == presence.OFFLINE:
            return notice("YOUR FRIEND IS OFFLINE", f"You can wait here. When {name} has started the game and chooses Join, "
                          "you are in their list, without a code.")
        return notice("YOUR FRIEND CAN JOIN YOU NOW", f"Create a match room and tell {name} to choose Join. You are in their list, "
                      "without a code.")

    @staticmethod
    def _row(number, name, players=0, size=2):
        return {"lobby_id": number, "name": name, "player_num": players, "player_num_max": size, "gamerelay_index": 0}

    @staticmethod
    def _rows(rows):
        return {"lobby_list_num": len(rows), "lobby_list": rows}

    async def _reach(self, session, friend, secret):
        try:
            channel = await self.node.dial(friend)
        except ConnectionError as error:
            log.info("%s", error)
            raise GameError("away") from error
        channel.send({"msgid": "HELLO", "rules": self.presence.rules, "copies": True, "able": self.party.board.able() if self.party else 0, "team": self.choice() == JOIN_TEAM, "name": self.friends.name,
                      "secret": secret.hex(), "player_hash": session.hashes[0],
                      "entry_hash": session.hashes[1], "param_check_sum": session.sums[0],
                      "entry_check_sum": session.sums[1], **private(session.address)})
        try:
            reply = await asyncio.wait_for(channel.receive(), 10)
        except asyncio.TimeoutError:
            reply = None
        if reply and reply.get("result") != "ERR_NOTREGISTERED" and (other := self.presence.version(reply)):
            channel.close()                                   # an older one lets us in, so it is up to us
            raise GameError(other)
        if not reply or reply.get("result") != OK:
            channel.close()
            if reply and reply.get("result") == OTHER:
                self.join_team(reply.get("team") is True)
            raise GameError(str(reply.get("result")) if reply else "away")
        self.friends.remember(friend, reply.get("name"))
        channel.steady.on = reply.get("copies") is True
        session.remote = channel
        channel.on_packet = self._from_host
        channel.on_report = lambda told: self.on_line(told)
        self._tasks.add(task := asyncio.create_task(self._from_friend(session, channel)))
        task.add_done_callback(self._tasks.discard)

    async def _from_friend(self, session, channel):
        self.theirs = None
        while (message := await channel.receive()) is not None:
            if message.get("msgid") in SHARED | PUSHED:
                self._send(session, message)
            elif message.get("msgid") == "PARTY":
                self.theirs = party.tidy(message)
        if session.remote is channel:                         # the friend's PC went away
            session.remote, session.place, self.theirs = None, (), None
            self.tunnel.forget()

    # --- commands -------------------------------------------------------

    async def _answer(self, session, message):
        """handle(), for the few commands that wait for another PC as well."""
        reply = self.handle(session, message)
        if waiting := reply.pop("", None):
            try:
                reply.update(await waiting or {})
            except GameError as error:
                reply["result"] = str(error)
            log.info("%s %s -> %s", session.peer, reply["msgid"], reply["result"])
        return reply

    def handle(self, session, message):
        if not isinstance(message, dict) or not isinstance(message.get("msgid"), str):
            raise ncl.ProtocolError("message has no msgid")
        name = message["msgid"]
        self._record(session, message)
        reply = {"msgid": name, "rqid": message.get("rqid", 0), "result": OK}
        handler = getattr(self, "do_" + name.removeprefix("CMD_").lower(), None)
        if name in NOTHING and session.user:
            reply.update(NOTHING[name])
        elif handler is None or not name.startswith("CMD_"):
            log.warning("%s sent %s, which is not implemented yet", session.peer, name)
            reply["result"] = "ERR_SERVERNOTREADY"
        elif name not in OPEN_COMMANDS and not session.user:
            log.warning("%s blocked from %s: not logged in", session.peer, name)
            reply["result"] = "ERR_LOGIN_FAILED"
        else:
            try:
                reply.update(handler(session, message) or {})
            except GameError as e:
                reply["result"] = str(e)
        told = "".join(f" {key}={str(message[key])[:40]!r}" for key in TELLING if message.get(key))
        log.log(logging.DEBUG if name in QUIET else logging.INFO, "%s %s%s -> %s", session.peer, name, told, reply["result"])
        return reply

    def _record(self, session, message):
        if self.data_dir is None:
            return
        entry = {"time": round(time.time(), 3), "server": session.role, "peer": session.peer,
                 "message": redact(message)}
        with open(os.path.join(self.data_dir, "messages.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, default=repr) + "\n")

    def do_get_svrlist(self, session, message):
        address = self.config["public_address"]
        if address == "auto":     # the address this client reached us on: home network or VPN
            address = session.port
        servers = [{"svrtype": role.upper(), "svrport": self.ports[role], "svraddr": address,
                    "max_player_num": self.config["max_connections"], "player_num": 0, "svrgid": i}
                   for i, role in enumerate(("account", "menu"), 1)]
        return {"server_num": len(servers), "svrlist": servers}

    def do_get_svrtime(self, session, message):
        return {"date": int(time.time())}

    def do_get_urllist(self, session, message):
        """Web pages on the player's own PC, see web pages in local.py."""
        rows = [{"type": kind, "url": f"http://127.0.0.1:{self.pages_port}/{kind}"} for kind in PAGES]
        return {"url_num": len(rows), "ulist": rows}

    def do_get_svrversion(self, session, message):
        """Echo the game's own versions, so it never asks for an update."""
        same = {k: message.get(k, "") for k in ("patch_version", "dlc_version", "livedata_version")}
        return {"version": same["patch_version"], **same, "eula_version": "", "eula_myclub_version": "",
                "eula_privacy_policy_version": "", "eula_privacy_notice_version": ""}

    def do_get_eula_nation_code(self, session, message):
        return {"nation_code": country()[0]}

    def do_get_eula_nation_list(self, session, message):
        code, name = country()          # one row, so there is nothing to choose
        return {"nation_list": [{"nation_code": code, "is_gdpr": "NO", "name": name}],
                "nation_list_num": 1}

    def do_get_globalinfotitlelist(self, session, message):
        return {"announce_info_list": [], "annnounce_info_list_num": 0}     # the game spells it like this

    def do_send_psid(self, session, message):
        return None

    def do_get_server_env(self, session, message):
        return None               # the client keeps its built-in defaults

    def do_get_challengecode(self, session, message):
        return {"challenge_code": base64.b64encode(self.stock.challenge).decode()}

    def do_login(self, session, message):
        try:
            return self._login(session, message)
        finally:
            self.on_change()

    def _login(self, session, message):
        self._leave_lobby(session)
        session.user, session.pid, session.hashes, session.sums = "", 0, (None, None), (None, None)
        user = message.get("username")
        if not isinstance(user, str) or not user:
            return {"result": "ERR_INVALID_ACCOUNT"}
        local = session.peer.startswith("127.")
        if self.friends:          # many copies send the same user name, so go by this PC's own
            user = self.friends.name
        if not (user in self.config["allowed_users"] or self.config["allow_unknown_users"]
                or local and self.config["allow_local"]):
            log.warning("%s: username %r is not in allowed_users", session.peer, user)
            if len(user) <= 64 and user.isprintable() and len(self.waiting) < 20:
                self.waiting[user] = session.peer.rpartition(":")[0]
            return {"result": "ERR_NOTREGISTERED"}
        if any(s.user == user and s.role == session.role for s in self._sessions):
            return {"result": "ERR_ALREADYLOGGEDIN"}
        players = message.get("parabin")       # the game nests its fingerprint in here
        players = players if isinstance(players, dict) else {}
        session.hashes = players.get("player_hash"), players.get("entry_hash")
        entry = None if self._is_stock(session) else self.stock.candidate(*session.hashes)
        if entry and self.clean and self.clean():
            self.use_stock(StockRule(self.stock.challenge, [entry]))
        elif entry:
            log.warning("%s: %r has edited players or other game files and can't play", session.peer, user)
        if local:
            self.candidate = None if self._is_stock(session) else entry
        session.user = user
        session.pid = player_id(self.node.address) if self.friends else self._pids.setdefault(user, len(self._pids) + 1)
        return None

    def do_check_cheat(self, session, message):
        """Always "fine": on ERR_CHEAT the game does not even show the lobbies, and nobody is
        to be refused. Whether these are the stock players matters in do_entry_game."""
        session.sums = message.get("param_check_sum"), message.get("entry_check_sum")
        if not self._may_play(session):
            log.warning("%s: not the stock players, can only watch: player_sum=%s entry_sum=%s", session.peer, *session.sums)
            self._not_playing(session)

    def do_get_playerlist(self, session, message):
        if not session.user:
            return {"result": "ERR_LOGIN_FAILED"}
        player = {"pid": session.pid, "date": int(time.time()), "point": 0,
                  "pname": {"name": session.user[:15]}, "match_num": 0, "division": "0", "rating": 1000}
        return {"player_count": 1, "player_data": player}     # one player, not a list

    def do_get_playerinfo(self, session, message):
        """The game's own user card. Only a name: this server keeps no statistics."""
        names = {s.pid: s.user for s in self._sessions if s.user}
        pid = message.get("pid")
        if pid not in names:
            raise GameError("ERR_PLAYERNOTEXIST")
        return {"pid": pid, "pname": {"name": names[pid][:15]}, "division": "0", "rating": 1000, "match_num": 0}

    def do_set_currentplayer(self, session, message):
        if not session.user:
            return {"result": "ERR_LOGIN_FAILED"}
        return {"key_size": 0}    # 0 = keep the built-in key

    def do_join_online_mode(self, session, message):
        return None if session.user else {"result": "ERR_LOGIN_FAILED"}

    def do_leave_online_mode(self, session, message):
        self._leave_lobby(session)

    do_disconnect = do_leave_online_mode

    def do_send_heartbeat(self, session, message):
        return None

    do_send_alive = do_send_heartbeat

    # --- lobbies --------------------------------------------------------

    def do_get_lobbylist(self, session, message):
        if not self.friends:
            return self._rows([self._row(i, name, self._count((i,)), self.config["max_connections"])
                               for i, name in self.hall.lobbies.items()])
        if self.restart and not self.clean():
            return self._rows([self._row(RESTART_ROW, RESTART_NAME), self._row(WHY_ROW, WHY_NAME)])
        if self.choice() in (JOIN, JOIN_TEAM):
            return {"": self._friends_list(session)}
        if self.friends.known:
            return {"": self._host_list(session)}
        return self._rows([self._row(HOST_ROW, FIRST_NAME)])

    def do_get_lobbyinfo(self, session, message):
        if session.notice:
            return session.notice
        return {"has_info": "NO", "title": "", "sentence_info": "", "sentence_intro": ""}

    def do_join_lobby(self, session, message):
        lobby = message.get("lobby_id")
        if self.friends:
            self._leave_lobby(session)
            if lobby == RESTART_ROW and self.restart:
                self.restart()
                raise GameError("ERR_LOBBYNOTFOUND")
            if lobby == CODE_ROW:
                self._save_copied()
                friend = (read_code(self.clipboard.paste()) or (None,))[0]
            else:
                friend = session.rows.get(lobby) if isinstance(lobby, int) else None
                if friend and self.choice() not in (JOIN, JOIN_TEAM):
                    self._enter_own(session, self._host_for(friend))
                    return {"gamerelay_web_url": ""}
            if friend and friend != self.node.address:
                return {"gamerelay_web_url": "", "": self._call(session, friend, self.friends.secret_of(friend))}
            if lobby == HOST_ROW and self.friends.known:
                news = HOSTING
            elif lobby in (HOST_ROW, SHARE_ROW):
                news = COPIED if self.clipboard.copy(self.friends.code(self.node.address)) else NOT_COPIED
            elif lobby == CODE_ROW:
                news = OWN_CODE if friend else NO_CODE
            elif lobby == WHY_ROW:
                news = EDITED
            else:
                raise GameError("ERR_LOBBYNOTFOUND")
            self._enter_own(session, news)
            return {"gamerelay_web_url": ""}
        if not isinstance(lobby, int) or lobby not in self.hall.lobbies:
            raise GameError("ERR_LOBBYNOTFOUND")
        self._leave_lobby(session)
        session.place = lobby, self.hall.blocks[0]
        return {"gamerelay_web_url": ""}

    def do_leave_lobby(self, session, message):
        self._leave_lobby(session)

    def do_get_blocklist(self, session, message):
        lobby = self._place(session)[0]
        rows = [{"name": f"Block {b}", "block_id": b, "player_num": self._count((lobby, b)),
                 "max_player_num": self.config["max_connections"]} for b in self.hall.blocks]
        return {"count": len(rows), "bklist": rows}

    def do_join_block(self, session, message):
        lobby, block = self._place(session)[0], message.get("block_id")
        if block not in self.hall.blocks:
            raise GameError("ERR_BLOCKNOTEXIST")
        self._leave_room(session)
        session.place = lobby, block

    def do_leave_block(self, session, message):
        self._leave_room(session)
        session.lists.clear()

    # --- rooms ----------------------------------------------------------

    def do_reqwatchl_roomlist(self, session, message):
        rows = self.hall.rows(self._place(session))
        session.lists[ROOM_LIST] = message.get("rqid", 0)
        return self._list("ADD", "room_id", rows)

    def do_createjoin_room(self, session, message):
        place = self._place(session)
        if session.room:
            raise GameError("ERR_ALREADYINROOM")
        self._enter(session, self.hall.create(place, message), "ADD")
        return {"room_id": session.room.id}

    def do_join_room_ntl(self, session, message):
        place = self._place(session)
        if session.room:
            raise GameError("ERR_ALREADYINROOM")
        room = self.hall.find(place, message.get("room_id"), message.get("password"))
        if room.state != "WAITING":       # the games can't take anybody in during a match: it ends for all of them
            raise GameError("ERR_ROOMSTATNOTMATCH")
        owner = room.members[room.owner]
        self._enter(session, room, "UPDATE")
        return {"room_owner": {"pid": owner.pid, "pname": {"name": owner.name}, **owner.address},
                "room_stat": room.state}

    def do_reqwatchl_roomplayerlist_ntl(self, session, message):
        """The game watches a room first and joins it right after."""
        room = self.hall.rooms.get(message.get("room_id")) if isinstance(message.get("room_id"), int) else None
        if room is None or room.place != self._place(session):
            raise GameError("ERR_ROOMNOTFOUND")
        session.lists[PLAYER_LIST] = message.get("rqid", 0), room.id
        return self._list("ADD", "pid", self._player_rows(session, room, room.members))

    def do_leave_room(self, session, message):
        self._room(session)
        self._leave_room(session)

    def do_set_room_option(self, session, message):
        room = self._owned(session)
        name, password = text(message.get("name"), 32), text(message.get("password", ""), 32, empty_ok=True)
        room.name, room.password = name, password
        self._room_changed(room)

    def do_set_gameenv(self, session, message):
        room = self._owned(session)
        try:
            room.set_env(message.get("game_env"))
        except GameError:
            log.warning("match settings refused: %s", str(message.get("game_env"))[:400])
            raise
        self._room_changed(room)
        for other in self._in_room(room):
            self._push(other, "CMD_WATCH_DECIDE_GAMEENV", {"game_env": room.env})

    def do_entry_game(self, session, message):
        """Take or give up a side. This is the last step before a match, so here the
        stock players are required, by both fingerprints: at login and in the lobbies."""
        room = self._room(session)
        if message.get("entry") in ("NO", "OFF", "FALSE"):
            room.drop_side(session.pid)
            if not room.in_match:
                self._match_over(room)
        elif not self._may_play(session):
            log.warning("%s: stock players not verified, side refused", session.peer)
            raise GameError(NOT_STOCK)
        else:
            room.take_side(session.pid, message.get("side"))
        self._member_changed(room, session.pid)
        member = room.members[session.pid]
        return {"entryflag": "YES" if member.side else "NO", "gameNum": member.game_no}

    def do_set_gamemember(self, session, message):
        """The owner's game says this once everybody has pressed start."""
        room = self._owned(session)
        room.start()
        self._set_state(room, "SETENV")

    def _set_state(self, room, state):
        if room.state != state:
            room.state = state
            self._tell_state(room, "StateChanged")
            self._room_changed(room)

    def _tell_state(self, room, event):
        """Events the game knows: OwnerChanged, AppointOwner (with the password), Kicked, StateChanged."""
        for s in self._in_room(room):
            self._push(s, "CMD_WATCH_ROOMSTATE", {"event": event, "owner_pid": room.owner, "state": room.state,
                                                  "password": room.password if s.pid == room.owner else ""})

    def do_leave_game(self, session, message):
        """Every game says this on its way back from a match."""
        room = self._room(session)
        room.drop_side(session.pid)
        self._member_changed(room, session.pid)
        self._match_over(room)

    def _match_over(self, room):
        """Somebody is back from the match; the last one opens the room again.

        It takes both steps. A game gets ready for the next match when RESULTWAIT turns into
        WAITING. If it goes straight to WAITING, the game keeps the players of the last match and
        adds everyone again: one controller moves two players, and the match breaks off.
        """
        if room.state != "WAITING":
            self._set_state(room, "RESULTWAIT")
            if not room.in_match:
                self._set_state(room, "WAITING")

    def do_get_entry_game(self, session, message):
        return self._room(session).entries()

    def do_get_gamerelay(self, session, message):
        """Team rooms only. Each PC tells its own game the address of its own door, see _stand_ins."""
        if self._room(session).kind != TEAM or not self.friends:
            raise GameError("ERR_SERVERNOTREADY")
        return {"gamerelay": {"gamerelay_index": 0, "ip_addr": "", "port": 0, "grid": 0}, "game_sycom": "0"}

    def do_send_ipandport_ntl(self, session, message):
        self._moved(session, message)
        if session.room:
            session.room.members[session.pid].address = session.address
            self._member_changed(session.room, session.pid)

    def do_get_ipandport_ntl(self, session, message):
        """Asked about everyone in the room, and about a room's owner while still outside it:
        the game measures the connection of the room that is highlighted in the list."""
        pid, place = message.get("pid"), self._place(session)
        rooms = [session.room] if session.room else [r for r in self.hall.rooms.values() if r.place == place and r.owner == pid]
        member = next((r.members[pid] for r in rooms if pid in r.members), None)
        if member is None:
            raise GameError("ERR_DIFFROOMUSER")
        return {**member.address, "pid": member.pid}

    def do_send_system_notice(self, session, message, name="CMD_WATCH_SYSTEM_NOTICE"):
        """Games talking to each other: "START:pid=..;time=..;" when they are about to connect
        directly, "END:.." after. Each waits 30 seconds for the others', so just pass it on."""
        room, data, pids = self._room(session), message.get("data"), message.get("pid_list")
        if not isinstance(data, str) or len(data) > 1024 or not isinstance(pids, list):
            raise GameError("ERR_INVALIDARG")
        for other in self._in_room(room):
            if other is not session and other.pid in pids:
                self._push(other, name, {"data": data})
        if data.startswith("END:"):
            for delay in CATCH_UP:
                asyncio.get_running_loop().call_later(delay, self._catch_up, session, room)

    def _catch_up(self, session, room):
        """A game that has just connected waits 10 seconds for word on the room from after
        that moment, and ignores what it was told before."""
        if session.room is room:
            self._push(session, "CMD_WATCH_DECIDE_GAMEENV", {"game_env": room.env})
            self._push(session, "CMD_WATCH_ENTRY_GAME", room.entries())
            self._flush()

    def do_send_notice(self, session, message):
        self.do_send_system_notice(session, message, "CMD_WATCH_NOTICE")

    def do_send_textchat(self, session, message):
        channel = message.get("channel")
        statement = text(message.get("statement"), 200)
        if channel == "ROOM":
            listeners = self._in_room(self._room(session))
        elif channel == "BLOCK":
            place = self._place(session)
            listeners = [s for s in self._sessions if s.place == place]
        else:
            raise GameError("ERR_INVALIDARG")
        for other in listeners:
            self._push(other, "CMD_WATCH_TEXTCHAT", {"channel": channel, "from_pid": session.pid,
                                                     "name": session.user, "statement": statement})

    # --- helpers --------------------------------------------------------

    @staticmethod
    def _place(session):
        if not session.place:
            raise GameError("ERR_NOBLOCKBELONG")
        return session.place

    @staticmethod
    def _room(session):
        if session.room is None:
            raise GameError("ERR_NOTINROOM")
        return session.room

    def _owned(self, session):
        room = self._room(session)
        if room.owner != session.pid:
            raise GameError("ERR_NOTROOMOWNER")
        return room

    def _count(self, prefix):
        return sum(s.place[:len(prefix)] == prefix for s in self._sessions)

    def _in_room(self, room):
        return [s for s in self._sessions if s.room is room]

    @staticmethod
    def _list(kind, key, rows):
        return {"list_type": kind, "list_num": len(rows), "list_key_name": key, "list_data": rows}

    def _room_changed(self, room, kind="UPDATE"):
        row = {"room_id": room.id} if kind == "DEL" else room.row()
        for s in self._sessions:
            if s.place == room.place and ROOM_LIST in s.lists:
                self._push(s, ROOM_LIST, self._list(kind, "room_id", [row]), s.lists[ROOM_LIST])

    def _member_changed(self, room, pid, kind="UPDATE"):
        """Tell the room about one player, and the lobby about the room."""
        for s in self._sessions:
            rqid, watched = s.lists.get(PLAYER_LIST, (0, None))
            if watched == room.id:
                rows = [{"pid": pid}] if kind == "DEL" else self._player_rows(s, room, [pid])
                self._push(s, PLAYER_LIST, self._list(kind, "pid", rows), rqid)
        for s in self._in_room(room):
            self._push(s, "CMD_WATCH_ENTRY_GAME", room.entries())
        self._room_changed(room)

    @staticmethod
    def _player_rows(session, room, pids):
        """Addresses behind a password are for those who got in."""
        rows = [room.player_row(pid) for pid in pids]
        if room.password and session.room is not room:
            rows = [{k: v for k, v in row.items() if k not in ADDRESS_FIELDS} for row in rows]
        return rows

    def _enter(self, session, room, kind):
        room.join(session.pid, session.user, session.address)
        session.room = room
        rqid, watched = session.lists.get(PLAYER_LIST, (0, None))
        if room.password and watched == room.id:                # now with addresses
            rows = [room.player_row(pid) for pid in room.members if pid != session.pid]
            self._push(session, PLAYER_LIST, self._list("UPDATE", "pid", rows), rqid)
        if kind == "ADD":
            self._room_changed(room, "ADD")
        else:
            self._member_changed(room, session.pid, "ADD")

    def _leave_room(self, session):
        room, session.room = session.room, None
        if room is None:
            return
        session.lists.pop(PLAYER_LIST, None)
        new_owner = room.leave(session.pid)
        if relay := self.relays.get(room.id):
            relay.left(session.pid)
        if not room.members:
            del self.hall.rooms[room.id]
            self.relays.pop(room.id, None)
            self._room_changed(room, "DEL")
            return
        self._member_changed(room, session.pid, "DEL")
        if new_owner:
            self._member_changed(room, room.owner)
            self._tell_state(room, "OwnerChanged")
        if not room.in_match:
            self._match_over(room)

    def _leave_lobby(self, session):
        self._leave_room(session)
        session.lists.clear()
        session.place, session.notice = (), None
        remote, session.remote = session.remote, None
        if remote:
            remote.close()
