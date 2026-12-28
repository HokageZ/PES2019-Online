"""Lobbies, blocks and rooms. Pure state: no sockets, no message formats
beyond the row layouts the game expects in its room and player lists."""
import hmac
import itertools
from dataclasses import dataclass, field

MAX_ROOMS = 50
# The game has two kinds of room. In a team room several people play in each team.
# People in one room, with those who do not play; and the numbers a player can hold on each side.
# In a team room everyone who is ready says AWAY, and the games agree on the sides later.
TEAM = "MULTI"
MOST = {TEAM: 22, "": 8}
ODD, EVEN = tuple(range(1, 23, 2)), tuple(range(2, 23, 2))
SIDES = {TEAM: {"HOME": ODD + EVEN, "AWAY": EVEN + ODD}, "": {"HOME": (1, 3), "AWAY": (2, 4)}}
WATCHING = -1        # the game takes every number from 0 for a player who is ready
# What the game itself sends for a new room nobody changed the settings of.
DEFAULT_ENV = {"cpuLevel": "HARDEST", "gametime": 10, "injury": "YES", "ball_type": 20,
               "exGame": "NO", "pkOnOff": "NO", "substitution": 3, "limitTime": "MIDDLE"}
MOST_ENV = {"ball_type": 0xFFFF, "substitution": 255}         # 120 for the others; the game has balls with high numbers
# Choices made when creating a room. We only pass them on to the room list.
OPTIONS = {"is_invite_limit": "NO", "vs_com": "PL_VS_PL", "is_anyplayers": "NO", "is_select_gk": "NO",
           "auto_start_num": 0, "game_rating_limit": "NONE"}
ADDRESS_FIELDS = ("host_addr", "reflexive_addr", "relayed_addr")


class GameError(Exception):
    """Carries one of the game's own ERR_ codes back to the client."""


def text(value, limit, empty_ok=False):
    if not isinstance(value, str) or len(value) > limit or not (value or empty_ok) or \
            any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise GameError("ERR_INVALIDARG")
    return value


def yes(value):
    return "YES" if value else "NO"


def address(message):
    """Keep only the well-formed parts of a CMD_SEND_IPANDPORT_NTL request."""
    out = {}
    for name in ADDRESS_FIELDS:
        value = message.get(name)
        if isinstance(value, dict) and isinstance(value.get("address_family"), int) \
                and isinstance(value.get("sa_data"), str) and len(value["sa_data"]) <= 64:
            out[name] = {"address_family": value["address_family"], "sa_data": value["sa_data"]}
    if isinstance(message.get("ntl_nat_type"), int):
        out["ntl_nat_type"] = message["ntl_nat_type"]
    return out


@dataclass
class Member:
    pid: int
    name: str
    entry_no: int
    side: str = ""
    game_no: int = -1
    lang: str = "EN"
    address: dict = field(default_factory=dict)


class Room:
    def __init__(self, room_id, place, name, password, max_players, options=OPTIONS, kind=""):
        self.id, self.place, self.name, self.kind = room_id, place, name, kind
        self.password, self.max_players = password, max_players
        self.members = {}
        self.owner = 0
        self.state = "WAITING"            # SETENV from everybody's start, RESULTWAIT from the first player back until the last
        self.in_match = set()             # who has not come back from it yet
        self.env, self.options = dict(DEFAULT_ENV), options
        self.random = False               # does everyone play with drawn players? See party.py
        self._entry = itertools.count(1)

    def join(self, pid, name, address=None, lang="EN"):
        if len(self.members) >= self.max_players:
            raise GameError("ERR_ROOMISFULL")
        self.members[pid] = Member(pid, name, next(self._entry), game_no=WATCHING, lang=lang, address=address or {})
        self.owner = self.owner or pid

    def leave(self, pid):
        """Remove a player; True when that moved ownership to someone else."""
        del self.members[pid]
        self.in_match.discard(pid)
        if self.owner != pid:
            return False
        self.owner = min(self.members.values(), key=lambda m: m.entry_no).pid if self.members else 0
        return bool(self.members)

    def take_side(self, pid, side):
        sides = SIDES[self.kind]
        if not isinstance(side, str) or side not in sides:
            raise GameError("ERR_INVALIDARG")
        me = self.members[pid]
        if me.side == side:
            return
        taken = {m.game_no for m in self.members.values()}
        free = [number for number in sides[side] if number not in taken]
        if not free:
            raise GameError("ERR_ENTRYISFULL")
        me.side, me.game_no = side, free[0]

    def drop_side(self, pid):
        """Stop playing and watch instead."""
        self.members[pid].side, self.members[pid].game_no = "", WATCHING
        self.in_match.discard(pid)

    def playing(self):
        return any(m.side for m in self.members.values())

    def start(self):
        self.in_match = {m.pid for m in self.members.values() if m.side}

    def set_env(self, env):
        if not isinstance(env, dict):
            raise GameError("ERR_INVALIDARG")
        clean = {}
        for key, default in DEFAULT_ENV.items():
            value = env.get(key, self.env[key])
            if isinstance(default, int):
                if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MOST_ENV.get(key, 120):
                    raise GameError("ERR_INVALIDARG")
            else:
                text(value, 16)
            clean[key] = value
        self.env = clean

    def row(self):
        """One entry of CMD_REQWATCHL_ROOMLIST. Never holds addresses or the password.
        The game leaves a room out of its list when fields are missing here."""
        owner = self.members[self.owner]
        gamers = []
        for m in self.members.values():
            gamer = {"pid": m.pid, "is_room_owner": yes(m.pid == self.owner),
                     "enter_no": m.entry_no, "game_no": m.game_no}
            gamers.append({**gamer, "side": m.side} if m.side else gamer)
        return {"room_id": self.id, "status": self.state, "game_phase": "DATASYNC", "name": self.name,
                "gameenv": self.env, "gamer_num": len(gamers), "gamer": gamers,
                "is_passwd": yes(self.password), "max_players": self.max_players, **self.options,
                "dlcontent": "DLC_ALL", "is_original_player": "NO", "owner_pname": {"name": owner.name},
                "owner_lang": owner.lang, "room_user_count": len(gamers), "room_number": self.id % 1000}

    def player_row(self, pid):
        """One entry of CMD_REQWATCHL_ROOMPLAYERLIST_NTL. Room members only: has addresses."""
        m = self.members[pid]
        row = {**m.address, "pid": pid, "room_player_id": m.entry_no, "room_entry_no": m.entry_no,
               "game_entry_no": m.game_no, "pname": {"name": m.name}, "lang": m.lang,
               "is_owner": yes(pid == self.owner), "is_quality_bad": "NO", "has_guest": "NO"}
        return {**row, "side": m.side} if m.side else row

    def entries(self):
        rows = [{"pid": m.pid, "entryNum": m.entry_no, "gameNum": m.game_no}
                for m in self.members.values() if m.side]
        return {"entry_count": len(rows), "entrygame": rows}


class Hall:
    """All lobbies. A place is a (lobby_id, block_id) pair; rooms live in a place."""

    def __init__(self, lobby_names, blocks=1):
        self.lobbies = dict(enumerate(lobby_names, 1))
        self.blocks = range(1, blocks + 1)
        self.rooms = {}
        self._ids = itertools.count(1)

    def create(self, place, message):
        if len(self.rooms) >= MAX_ROOMS:
            raise GameError("ERR_ROOMTOOMANY")
        players = message.get("max_players", 2)
        kind = TEAM if message.get("match_type") == TEAM else ""
        if isinstance(players, bool) or not isinstance(players, int) or not 2 <= players <= MOST[kind]:
            raise GameError("ERR_INVALIDARG")
        # use_original_player asks for edited or home-made players. Team rooms do by default. Nobody
        # has any online, so the answer is not "no" but a room without them, see Room.row.
        room = Room(next(self._ids), place, text(message.get("name"), 32),
                    text(message.get("password", ""), 32, empty_ok=True), players,
                    {k: message[k] if isinstance(message.get(k), type(v)) and len(str(message[k])) <= 16 else v
                     for k, v in OPTIONS.items()}, kind)
        self.rooms[room.id] = room
        return room

    def find(self, place, room_id, password):
        room = self.rooms.get(room_id) if isinstance(room_id, int) else None
        if room is None or room.place != place:
            raise GameError("ERR_ROOMNOTFOUND")
        if room.password and not hmac.compare_digest(room.password.encode(), str(password or "").encode()):
            raise GameError("ERR_PASSWDINCORRECT")
        return room

    def rows(self, place):
        return [r.row() for r in self.rooms.values() if r.place == place]
