"""The meeting point of a team match: the game relay, which the games of a team room talk to.

In a team room up to 22 games take part. They do not call each other as two games do
(tunnel.py); all of them send to one server, which passes everything on. It runs on the
host's PC. Friends' games reach it through the friend network, see Door.

Each game sends a packet about every 19 ms, encrypted with a key we choose. In it are
numbered streams that are repeated until they arrive, one for each of the game's channels.
Layouts: docs/PROTOCOL.md, "Team rooms and the relay".
"""
import asyncio
import base64
import collections
import logging
import math
import os
import random
import struct
import time
import zlib

log = logging.getLogger("pes19")

# Both ship in every copy of the game, so they hide nothing from anybody.
FIRST_KEY = (
    "+qG7TxiAwVYt8utglov6/6v4ETx4Ze/TWfMTkZZ0F5l4QzsDrxW9bCwWf7dtX0oaZh4OVoAekjx4fnSHzOvmqIYjlBYWyCgXraOWw2G+"
    "Ii++MoankfcN0shAHZ3MMnpy5M52MuPLjKMmfQ0sM1D6HYctTzaV3pP+CTUwJcL79KKkAdzz2HVOrrvw59V9a2om/1nHUcKEsUePhNrD"
    "EmNLRvNnZ0IqYSSayklUqkUee8671OY4lUJzoJQG+6ciqu1z1e9K9ZHwyGOr/gy0hAeQiA0cKDtMm+wcD1iX4Cw9FshCO/h5QEtjCUGZ"
    "3T5N22ecXrNpIrQtxRlfUvi+ixn8pQ=="
)
KEY_COVER = bytes.fromhex("a977d392db0e55b99d1641c2d4f82739")

MOST_PLAYERS = 22
LONGEST = 2048                    # bytes in one packet; the games stay below 1500
ROOM = 900                        # bytes of streams we put into one packet, so that it passes any network
GAP = 0.012                       # seconds between two packets to the same game, unless there is no hurry
SILENCE = 30                      # seconds until a game that says nothing counts as gone; loading a match may block it
AHEAD = 4096                      # units a game may be ahead of what has arrived
UNDER_WAY = 600                   # units of a stream sent and not confirmed yet: 22 inputs a frame for almost half a second
BACKLOG = 20000                   # units waiting for a game that does not take them any more
SAME = b"\xfa"                    # an input: as in the frame before
LATE = 2000                       # units kept for a game that has not opened their channel yet
FRAMES = 60                       # of a match in one second
LEAD = 2                          # a game sends its input this many frames before the match needs it
MOST_EXTRA = 30                   # frames we add to that at most, half a second
RESERVE = 0.1                     # seconds of them at most that are for an uneven line
MOST_ADDED = 15                   # frames in one step, more do not fit into the message to the game
STEADY = 2                        # seconds until we believe that a line has got longer
FEW = 30                          # inputs we must have measured before; a game that still loads answers late

LINK, CHANNELS, MEMBERS, INPUT, ADDED = 0, 1, 5, 9, 13         # streams with a meaning of their own
# What the games use a channel for: talk with the server, to one player, to everyone else.
SERVER, ONE, OTHERS = 0, 1, 2
USE = {MEMBERS: SERVER, INPUT: SERVER, 10: OTHERS, 11: SERVER, 12: OTHERS, ADDED: SERVER, 14: ONE, 15: OTHERS}
MATCH = INPUT, 10, 12             # what the games count: not one unit may be missing there


# --- encryption ---------------------------------------------------------

def key_stream(key, length):
    """RC4. The game starts it anew for every packet, so its beginning is all there is."""
    s, j = list(range(256)), 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) & 255
        s[i], s[j] = s[j], s[i]
    i = j = 0
    out = bytearray()
    for _ in range(length):
        i = (i + 1) & 255
        j = (j + s[i]) & 255
        s[i], s[j] = s[j], s[i]
        out.append(s[(s[i] + s[j]) & 255])
    return bytes(out)


class Cipher:
    """Every byte is also mixed with the encrypted one before it."""

    def __init__(self, key):
        self._stream = key_stream(key, LONGEST)

    def encrypt(self, data):
        out, last = bytearray(), 0xEA
        for byte, key in zip(data, self._stream):
            last ^= byte ^ key
            out.append(last)
        return bytes(out)

    def decrypt(self, data):
        size = len(data)
        if not size:
            return b""
        return (int.from_bytes(data, "big") ^ int.from_bytes(b"\xea" + data[:-1], "big")
                ^ int.from_bytes(self._stream[:size], "big")).to_bytes(size, "big")


FIRST, COVER = Cipher(base64.b64decode(FIRST_KEY)), key_stream(KEY_COVER, 256)
IS_KEY, IS_ZIPPED = 0x80, 0x40


def checksum(data):
    """The one of the internet protocols."""
    data += bytes(len(data) & 1)
    total = sum(struct.unpack(f">{len(data) // 2}H", data))
    while total >> 16:
        total = (total & 0xffff) + (total >> 16)
    return ~total & 0xffff


def seal(content, is_key=False):
    head = random.getrandbits(6) | (IS_KEY if is_key else 0)
    body = checksum(bytes((head, 0, 0)) + content).to_bytes(2, "big") + content
    zipped = zlib.compress(body)
    return bytes([head | IS_ZIPPED]) + zipped if len(zipped) < len(body) else bytes([head]) + body


def unseal(packet):
    """(is it a key, content), or None if it is damaged or made with another key."""
    if len(packet) < 3:
        return None
    head, body = packet[0], packet[1:]
    if head & IS_ZIPPED:
        try:
            body = zlib.decompressobj().decompress(body, LONGEST)
        except zlib.error:
            return None
        head &= ~IS_ZIPPED
    if len(body) < 2 or checksum(bytes((head, 0, 0)) + body[2:]) != int.from_bytes(body[:2], "big"):
        return None
    return bool(head & IS_KEY), body[2:]


# --- packets ------------------------------------------------------------

class Section:
    """One stream's part of a packet."""

    def __init__(self, stream, expected=0, runs=(), loose=((), ())):
        self.stream, self.expected = stream, expected       # the first unit the sender has not got yet
        self.runs, self.loose = runs, loose                 # [(number of its first unit, [unit])]; sent once and never again


def pack(number, sections, receipt=None):
    out = bytearray(struct.pack(">IB", number, 0x40 if receipt else 0))
    if receipt:
        out += struct.pack(">IB", *receipt)
    for part in sections:
        first, second = part.loose
        out += struct.pack(">BBI", part.stream << 4, part.stream << 4 | (2 if part.runs else 0) | (1 if first or second else 0),
                           part.expected)
        if part.runs:
            out.append(len(part.runs) - 1)
            for start, units in part.runs:
                data = b"".join(bytes([len(u)]) + u for u in units)
                out += struct.pack(">IH", start, len(data) - 1) + data
        if first or second:
            out.append((0x80 if first else 0) | (0x40 if second else 0))
            for group in filter(None, part.loose):
                out.append(len(group) - 1)
                for data in group:
                    out += struct.pack(">H", len(data) - 1) + data
    return bytes(out)


def unpack(data):
    """(number, wants a receipt, [Section]). Raises ValueError, IndexError or struct.error on anything odd."""
    number, flags = struct.unpack_from(">IB", data)
    at, sections = 10 if flags & 0x40 else 5, []

    def take(size):
        nonlocal at
        at += size
        if at > len(data):
            raise ValueError("packet too short")
        return data[at - size:at]

    while at < len(data):
        head, kind, expected = struct.unpack(">BBI", take(6))
        runs, loose = [], ([], [])
        if kind & 2:
            for _ in range(take(1)[0] + 1):
                start, size = struct.unpack(">IH", take(6))
                units, rest = [], take(size + 1)
                while rest:
                    units.append(rest[1:1 + rest[0]])
                    if len(units[-1]) != rest[0]:
                        raise ValueError("unit too short")
                    rest = rest[1 + rest[0]:]
                runs.append((start, units))
        if kind & 1:
            groups = take(1)[0]
            for group, bit in zip(loose, (0x80, 0x40)):
                if groups & bit:
                    for _ in range(take(1)[0] + 1):
                        group.append(take(int.from_bytes(take(2), "big") + 1))
        sections.append(Section(head >> 4, expected, runs, loose))
    return number, bool(flags & 0x80), sections


class Stream:
    """Both directions of one numbered stream. Numbers count units: up to 255 bytes that stay together."""

    def __init__(self, number):
        self.number = number
        self.expected, self._early = 0, {}                  # from the game
        self._first, self._out, self._sent = 0, [], []      # to the game; of each unit, when it was sent, how often, and since when we have it
        self.loose = ([], [])
        self.took = None                                    # how long the unit confirmed last was on its way

    def arrived(self, start, units):
        """All units that are complete and in order now."""
        for number, unit in enumerate(units, start):
            if self.expected <= number < self.expected + AHEAD:
                self._early.setdefault(number, unit)
        ready = []
        while self.expected in self._early:
            ready.append(self._early.pop(self.expected))
            self.expected += 1
        return ready

    def write(self, unit, loose=None, now=0):
        if loose is not None:
            self.loose[loose].append(unit)
        else:
            self._out.append(unit)
            self._sent.append((0, 0, now))

    def waiting(self):
        return len(self._out)

    def confirmed(self, expected, now):
        """The game has everything before `expected`. How long the last unit took, if that can be told."""
        done = min(expected - self._first, len(self._out))
        if done <= 0:
            return None
        when, times, since = self._sent[done - 1]
        self.took = now - since
        del self._out[:done], self._sent[:done]
        self._first += done
        return now - when if times == 1 else None

    def section(self, now, patience, room, copies=1):
        """What to send now: new units (in `copies` packets one after the other) and those that must
        have got lost. And how many bytes are left for others."""
        runs, last = [], None
        for i, unit in enumerate(self._out[:UNDER_WAY]):
            when, times, since = self._sent[i]
            if times >= copies and now - when < patience:
                continue
            if room < len(unit) + 7:
                break
            room -= len(unit) + (1 if last == i - 1 else 7)
            self._sent[i], number = (now, times + 1, since), self._first + i
            if runs and last == i - 1:
                runs[-1][1].append(unit)
            else:
                runs.append((number, [unit]))
            last = i
        loose, self.loose = self.loose, ([], [])
        return Section(self.number, self.expected, runs, loose), room

    def fresh(self):
        return bool(self.loose[0] or self.loose[1] or self._sent and not self._sent[-1][1])


class Twice:
    """The packets of a friend's game on their way to the relay: each one also travels along with the next.

    A game repeats an input that got lost only after 110 ms, and the match stands still until then.
    """

    def __init__(self):
        self._before = b""
        self._seen = collections.deque(maxlen=8)

    def pack(self, packet):
        before, self._before = self._before, packet
        return len(packet).to_bytes(2, "big") + packet + (before if len(before) + len(packet) < ROOM else b"")

    def unpack(self, data):
        """The packets in it that are new."""
        size = 2 + int.from_bytes(data[:2], "big")
        packet, before = data[2:size], data[size:]
        new = [before] if before and before not in self._seen else []
        if packet not in self._seen or len(packet) < 40:         # the game asks for a key until it gets the answer
            new.append(packet)
        self._seen.extend(new)
        return new


# --- the relay ----------------------------------------------------------

class Player:
    """The line to one game."""

    def __init__(self, relay, number, who, send):
        self.relay, self.number, self.who, self.send = relay, number, who, send
        self.heard, self._seed, self._cipher, self._timer = relay.clock(), None, None, None
        self._begin()

    def _begin(self):
        self.open = set()                 # channels the game listens on
        self.streams = {n: Stream(n) for n in (LINK, CHANNELS)}
        self._packets, self._receipt, self._command = 0, None, b""
        self._last, self.trip = 0, 0.05   # when we last sent; seconds there and back
        self._kept = {}                   # channel -> [(sender, unit)] from before it was open
        self._new_match()

    def _new_match(self):
        self._ways = collections.deque(maxlen=60)       # seconds until an input was confirmed
        self.extra, self._told = 0, 0     # frames added to this player's inputs; those the game has been told of, but not added yet
        self._short, self._since = 0, 0   # frames that are missing, and since when

    def received(self, packet):
        self.heard = self.relay.clock()
        if len(packet) < 40 and (opened := unseal(FIRST.decrypt(packet))) and opened[0] and len(opened[1]) == 4:
            if opened[1] != self._seed:                      # not the same question again
                self._seed, self._key = opened[1], os.urandom(256)
                self._cipher = Cipher(self._key)
                self._begin()
            self.send(FIRST.encrypt(seal(bytes(a ^ b for a, b in zip(self._key, COVER)), is_key=True)))
            return
        content = unseal(self._cipher.decrypt(packet)) if self._cipher and len(packet) <= LONGEST else None
        if content is None:
            return
        try:
            number, wants_receipt, sections = unpack(content[1])
        except (ValueError, IndexError, struct.error) as error:
            log.debug("relay: odd packet from player %d: %s", self.number, error)
            return
        if wants_receipt:
            self._receipt = number, self.heard
        for part in sections:
            stream = self.stream(part.stream)
            if (trip := stream.confirmed(part.expected, self.heard)) is not None:
                self.trip += (trip - self.trip) / 8
            if part.stream == INPUT and stream.took is not None:
                self._ways.append(stream.took)
                stream.took = None
            for start, units in part.runs:
                for unit in stream.arrived(start, units):
                    self.relay.unit(self, part.stream, unit)
            for group, units in enumerate(part.loose):
                for unit in units:
                    self.relay.unit(self, part.stream, unit, group)
        for channel in [c for c in self._kept if self._ready(c)]:
            for _, unit in self._kept.pop(channel):
                self.write(channel, unit)
        self.soon()

    def stream(self, number):
        return self.streams.get(number) or self.streams.setdefault(number, Stream(number))

    def command(self, stream, unit):
        """The game opens and closes the line itself (one byte) and channels (command, channel)."""
        if stream == LINK:
            for byte in unit:
                if byte & 0x90 == 0x80:
                    self.stream(LINK).write(b"\x90")
                elif byte & 0x50 == 0x40:
                    self.stream(LINK).write(b"\x50")
                    self.open.clear()
                    self.relay.changed()
            return
        self._command += unit
        while len(self._command) >= 2:
            command, channel = self._command[:2]
            self._command = self._command[2:]
            if command == 0x80:
                self.open.add(channel)
                if channel == INPUT:
                    self._new_match()
                self.stream(CHANNELS).write(bytes((0x90, channel)))
            elif command == 0x40:
                self.open.discard(channel)
                self._kept.pop(channel, None)
                self.relay.finished(self.number, channel)
                self.stream(CHANNELS).write(bytes((0x50, channel)))
            if channel == MEMBERS:
                self.relay.changed()

    def _ready(self, channel):
        """The game has opened it and knows that we know."""
        return channel in self.open and not self.stream(CHANNELS).waiting()

    def pass_on(self, sender, channel, unit, loose):
        """From another game. They do not start a match at the same moment, and the first units may be
        here before this game listens. It would never notice that it missed them: it counts inputs, and
        all later ones would be for the wrong frame."""
        if channel in MATCH and loose is None and MEMBERS in self.open and (channel in self._kept or not self._ready(channel)):
            kept = self._kept.setdefault(channel, [])
            if len(kept) < LATE:
                kept.append((sender, unit))
        elif channel in self.open:
            self.write(channel, unit, loose)

    def forget(self, sender, channel=None):
        """Their match is over; what they sent for it must not end up in the next one."""
        for number in [c for c in self._kept if channel in (None, c)]:
            self._kept[number] = [k for k in self._kept[number] if k[0] != sender]
            if not self._kept[number]:
                del self._kept[number]

    def write(self, channel, unit, loose=None):
        stream = self.stream(channel)
        stream.write(unit, loose, self.relay.clock())
        if stream.waiting() > BACKLOG:
            log.info("relay: player %d takes nothing any more", self.number)
            self.relay.leave(self.number)
        else:
            self.soon()

    def soon(self):
        """Send at once, or a moment later if we just did: what comes in until then goes along."""
        if self._timer is None:
            wait = self._last + GAP - self.relay.clock()
            if wait <= 0:
                self._flush()
            else:
                self._timer = self.relay.later(wait, self._flush)

    def _flush(self):
        self._timer = None
        if self._cipher is None:
            return
        self._last = now = self.relay.clock()
        receipt, self._receipt = self._receipt, None
        if receipt:
            receipt = receipt[0], min(255, int((now - receipt[1]) * 1000))
        room, sections = ROOM, []
        for number, stream in sorted(self.streams.items()):
            # The match stands still while one input is missing. They are tiny, so each goes into
            # three packets: then a lost packet costs no time.
            section, room = stream.section(now, min(0.5, max(0.1, self.trip * 1.5 + 0.02)), room, 3 if number == INPUT else 1)
            sections.append(section)
        self.send(self._cipher.encrypt(seal(pack(self._packets, sections, receipt))))
        self._packets += 1
        if any(stream.fresh() for stream in self.streams.values()):
            self.soon()

    def inputs(self, unit):
        """The inputs for the match that become of this one.

        A game makes one input for each frame it plays, LEAD frames ahead, and plays a frame once
        it has everybody's input for it. If the way to the relay and back takes longer than LEAD
        frames, the match has to wait for this player in every frame and runs in slow motion. So
        we repeat an input of theirs a few times. All games see the same, their match stays the
        same, and from then on this player's inputs come that many frames earlier.

        A game compares the inputs it sent with those that came back. So it has to know of ours before
        they arrive. It can't be told that we leave some out again: they stay until the match is over,
        and a line that is slow only for a moment gets none.
        """
        if unit != SAME or ADDED not in self.open:
            return [unit]
        if self._told:
            if self.stream(ADDED).waiting():
                return [unit]
            added, self._told = self._told, 0
            self.extra += added
            return [unit] * (1 + added)
        if len(self._ways) < FEW:
            return [unit]
        ways = sorted(self._ways)
        usual, most = ways[len(ways) // 2], ways[len(ways) * 8 // 10]
        needed = math.ceil((usual + min(most - usual, RESERVE)) * FRAMES) + 1 - LEAD
        short, now = min(MOST_EXTRA, needed) - self.extra, self.relay.clock()
        if short <= 0:
            self._short = 0
            return [unit]
        self._short, self._since = (min(self._short, short), self._since) if self._short else (short, now)
        if now - self._since >= STEADY or not self.extra and short > LEAD:
            self._told, self._short = min(self._short, MOST_ADDED), 0
            self.write(ADDED, bytes([0x80 | self._told]))        # 0x80: the first player at that PC
            log.info("relay: player %d is %d ms away, %d frames added", self.number, usual * 1000, self.extra + self._told)
        return [unit]

    def close(self):
        self.open.clear()
        if self._timer:
            self._timer.cancel()


class Relay:
    """One team room's."""

    def __init__(self, clock=time.perf_counter, later=None):
        self.clock = clock
        self.later = later or (lambda wait, call: asyncio.get_running_loop().call_later(wait, call))
        self.players = {}                 # number -> Player

    def received(self, who, packet, send):
        """A packet from the game `who`; send(packet) takes an answer to it."""
        player = next((p for p in self.players.values() if p.who == who), None)
        if player is None:
            free = set(range(1, MOST_PLAYERS + 1)) - set(self.players)
            if not free:
                return
            player = self.players[min(free)] = Player(self, min(free), who, send)
        player.send = send                # to where they are now
        player.received(packet)
        now = self.clock()
        for gone in [p.number for p in self.players.values() if now - p.heard > SILENCE]:
            log.info("relay: player %d is silent", gone)
            self.leave(gone)

    def left(self, who):
        for number in [n for n, p in self.players.items() if p.who == who]:
            self.leave(number)

    def leave(self, number):
        if player := self.players.pop(number, None):
            known = MEMBERS in player.open
            player.close()
            self.finished(number)
            if known:
                self.changed()

    def finished(self, number, channel=None):
        for player in self.players.values():
            player.forget(number, channel)

    def close(self):
        for player in self.players.values():
            player.close()
        self.players.clear()

    def changed(self):
        """Tell everyone who is here: a byte for each, first the server's (0)."""
        here = sorted(p.number for p in self.players.values() if MEMBERS in p.open)
        for player in self.players.values():
            if MEMBERS in player.open:
                player.write(MEMBERS, bytes([0] + [n | 0x80 | (0x40 if n == player.number else 0) for n in here]))

    def unit(self, sender, channel, unit, loose=None):
        """What a game sent on a channel."""
        if channel in (LINK, CHANNELS):
            return sender.command(channel, unit)
        use = USE.get(channel, SERVER)
        if channel == INPUT:              # the sender's own comes back too: the match runs on what the relay says
            for unit in sender.inputs(unit):
                for player in list(self.players.values()):
                    player.pass_on(sender.number, INPUT, bytes([sender.number << 3]) + unit, loose)
        elif use != SERVER and unit:
            receiver = None
            if use == ONE:
                if len(unit) < 2 or not unit[0] & 0x80:
                    return                # for the server; the games get along without an answer
                receiver, unit = unit[0] >> 1 & 31, unit[2:]
            unit = (0x4000 | sender.number << 4).to_bytes(2, "big") + unit
            for player in list(self.players.values()):
                if player is not sender and receiver in (None, player.number):
                    player.pass_on(sender.number, channel, unit, loose)


class Door(asyncio.DatagramProtocol):
    """Where the game on this PC finds the relay, whichever PC that runs on."""

    def __init__(self, take):
        self._take, self._transport, self._game = take, None, None        # take(packet) carries one on to the relay
        self.place = None

    async def open(self, host):
        await asyncio.get_running_loop().create_datagram_endpoint(lambda: self, local_addr=(host, 0))
        return self

    def connection_made(self, transport):
        self._transport, self.place = transport, transport.get_extra_info("sockname")[:2]

    def datagram_received(self, data, sender):
        self._game = sender
        self._take(data)

    def error_received(self, error):                          # the game closed its port
        pass

    def deliver(self, packet):
        if self._transport and self._game:
            self._transport.sendto(packet, self._game)

    def close(self):
        if self._transport:
            self._transport.close()
