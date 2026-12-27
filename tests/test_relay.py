"""The relay of team rooms, with games made of a few lines and a network that loses packets."""
import os
import random
import unittest
import zlib

from pes19 import relay as r


VECTOR = "d57281f005fa6dda6173f22db6567a58023b61"


class Clock:
    def __init__(self):
        self.now, self.calls = 100.0, []

    def __call__(self):
        return self.now

    def later(self, wait, call):
        entry = [self.now + wait, call]
        self.calls.append(entry)
        return type("Timer", (), {"cancel": lambda _: entry in self.calls and self.calls.remove(entry)})()

    def pass_(self, seconds):
        end = self.now + seconds
        while due := [c for c in self.calls if c[0] <= end]:
            entry = min(due, key=lambda c: c[0])
            self.calls.remove(entry)
            self.now = max(self.now, entry[0])
            entry[1]()
        self.now = end


class Game:
    """The game's end of the line: asks for a key, opens the line and its channels, repeats what got lost."""

    def __init__(self, send, clock):
        self.send, self.clock, self.seed, self.cipher = send, clock, os.urandom(4), None
        self.streams, self.number = {n: r.Stream(n) for n in (0, 1)}, 0
        self.got = {}                                # channel -> units, in order
        self.loose = {}

    def ask(self):
        self.send(r.FIRST.encrypt(r.seal(self.seed, is_key=True)))

    def received(self, packet):
        if self.cipher is None:
            is_key, cover = r.unseal(r.FIRST.decrypt(packet))
            assert is_key and len(cover) == 256
            self.cipher = r.Cipher(bytes(a ^ b for a, b in zip(cover, r.COVER)))
            self.streams[0].write(b"\x80")
            return
        if (opened := r.unseal(self.cipher.decrypt(packet))) is None:
            return                                   # the answer to an earlier question for the key
        for part in r.unpack(opened[1])[2]:
            stream = self.stream(part.stream)
            stream.confirmed(part.expected, self.clock())
            for start, units in part.runs:
                self.got.setdefault(part.stream, []).extend(stream.arrived(start, units))
            self.loose.setdefault(part.stream, []).extend(part.loose[0] + part.loose[1])

    def stream(self, number):
        return self.streams.setdefault(number, r.Stream(number))

    def open(self, *channels):
        for channel in channels:
            self.stream(1).write(bytes((0x80, channel)))

    def say(self, channel, unit, loose=None):
        self.stream(channel).write(unit, loose)

    def tick(self):
        if self.cipher is None:
            return self.ask()
        sections = [s.section(self.clock(), 0.11, 900)[0] for _, s in sorted(self.streams.items())]
        self.send(self.cipher.encrypt(r.seal(r.pack(self.number, sections))))
        self.number += 1


class Party:
    """A relay with games around it. `loss`: the share of packets that never arrive."""

    def __init__(self, count, loss=0.0, seed=1):
        self.clock, self.random, self.loss = Clock(), random.Random(seed), loss
        self.relay, self.games = r.Relay(self.clock, self.clock.later), []
        for _ in range(count):
            self.add()

    def add(self):
        who = len(self.games) + 1
        game = Game(lambda p: self.lucky() and self.relay.received(who, p, lambda a: self.lucky() and game.received(a)), self.clock)
        self.games.append(game)
        game.ask()
        self.run(0.2)
        game.open(5, 9, 10, 11, 12, 13, 14, 15)
        self.run(0.2)
        return game

    def lucky(self):
        return self.random.random() >= self.loss

    def run(self, seconds, but=()):
        for _ in range(round(seconds / 0.019)):
            for game in self.games:
                if game not in but:
                    game.tick()
            self.clock.pass_(0.019)


class Layers(unittest.TestCase):
    def test_encryption(self):
        # made with the code that talked to the real game first
        self.assertEqual(r.Cipher(b"k" * 256).encrypt(b"PES 2019 team match").hex(), VECTOR)
        for size in (0, 1, 70, 1400):
            data = os.urandom(size)
            self.assertEqual(r.FIRST.decrypt(r.FIRST.encrypt(data)), data)
            for content in (data, bytes(size)):
                self.assertEqual(r.unseal(r.seal(content, size == 1)), (size == 1, content))

    def test_damaged_packets_are_noticed(self):
        packet = r.seal(bytes(range(60)))
        self.assertTrue(all(r.unseal(packet[:i] + bytes([packet[i] ^ 0x55]) + packet[i + 1:]) in (None, (True, bytes(range(60))))
                            for i in range(1, len(packet))))
        self.assertIsNone(r.unseal(bytes([r.IS_ZIPPED]) + zlib.compress(bytes(10 ** 7))))     # small, but huge inside
        for junk in (b"", b"\0", b"\xff" * 9):
            self.assertIsNone(r.unseal(junk))

    def test_packets_from_the_real_game(self):
        for text in ("00000000 00 00 00 00000000 01 01 00000000 0180",
                     "0000001b 80 00 00 00000000 10 10 00000000"):
            packet = bytes.fromhex(text.replace(" ", ""))
            try:
                r.unpack(packet)
            except (ValueError, IndexError, r.struct.error):
                pass                                 # odd ones end in one of these, see Player.received
        parts = [r.Section(9, 5, [(7, [b"ab", b"c"])], ([b"x"], [b"yz"])), r.Section(12, 3)]
        packet = r.pack(3, parts, (9, 2))
        number, receipt, again = r.unpack(packet)
        self.assertEqual((number, receipt, r.pack(3, again, (9, 2))), (3, False, packet))
        for size in range(5, len(packet)):
            try:
                r.unpack(packet[:size])
            except (ValueError, IndexError, r.struct.error):
                pass


class Rooms(unittest.TestCase):
    def test_everyone_learns_who_is_here(self):
        party = Party(3)
        self.assertEqual([g.got[5][-1].hex() for g in party.games], ["00c18283", "0081c283", "008182c3"])
        self.assertEqual(party.games[0].got[0], [b"\x90"])
        self.assertEqual(party.games[0].got[1], [bytes((0x90, c)) for c in (5, 9, 10, 11, 12, 13, 14, 15)])
        party.relay.left(2)
        party.run(0.2, but=party.games[1:2])
        self.assertEqual([party.games[i].got[5][-1].hex() for i in (0, 2)], ["00c183", "0081c3"])
        party.games.append(party.add())                                              # the place is free again
        self.assertEqual(party.games[0].got[5][-1].hex(), "00c18283")

    def test_channels_lead_where_they_should(self):
        a, b, c = (party := Party(3)).games
        a.say(12, b"checksum")
        a.say(15, b"loose", 1)
        b.say(14, (0x8000 | 3 << 9).to_bytes(2, "big") + b"just for you")
        b.say(14, b"\0\0for the server")
        c.say(13, b"\x10\x30\xe0")
        c.say(11, b"settings")
        party.run(0.2)
        self.assertEqual([g.got.get(12) for g in (a, b, c)], [None, [b"\x40\x10checksum"], [b"\x40\x10checksum"]])
        self.assertEqual([g.loose.get(15) for g in (a, b, c)], [[], [b"\x40\x10loose"], [b"\x40\x10loose"]])
        self.assertEqual([g.got.get(14) for g in (a, b, c)], [None, None, [b"\x40\x20just for you"]])
        self.assertTrue(all(g.got.get(n) is None for g in (a, b, c) for n in (11, 13)))

    def test_every_game_gets_the_same_match_even_when_packets_get_lost(self):
        party = Party(4, loss=0.2)
        party.run(2)
        for frame in range(300):
            for number, game in enumerate(party.games, 1):
                game.say(9, bytes((number, frame & 255)))
            party.run(0.019)
        party.run(3)
        for game in party.games:
            for number in range(1, 5):                   # each player's own inputs too, complete and in order
                self.assertEqual([u[2] for u in game.got[9] if u[0] == number << 3], [f & 255 for f in range(300)])

    def test_a_big_exchange_does_not_hold_up_the_inputs(self):
        a, b = (party := Party(2)).games
        for i in range(2000):
            a.say(10, i.to_bytes(2, "big") * 8)
        a.say(9, b"\xfa")
        party.run(0.06)
        self.assertEqual(b.got[9], [b"\x08\xfa"])
        party.run(20)
        self.assertEqual(b.got[10], [b"\x40\x10" + i.to_bytes(2, "big") * 8 for i in range(2000)])

    def test_who_is_silent_is_gone_and_can_come_back(self):
        a, b = (party := Party(2)).games
        party.run(r.SILENCE + 1, but=[b])
        self.assertEqual(a.got[5][-1].hex(), "00c1")
        b.tick()                                         # with a key nobody knows any more
        party.run(0.1, but=[b])
        self.assertEqual(a.got[5][-1].hex(), "00c1")
        party.games.remove(b)
        party.add()
        self.assertEqual(a.got[5][-1].hex(), "00c182")

    def test_closing_the_line(self):
        a, b = (party := Party(2)).games
        b.stream(0).write(b"\x40")
        party.run(0.2)
        self.assertEqual((b.got[0], a.got[5][-1].hex()), ([b"\x90", b"\x50"], "00c1"))

    def test_junk_and_too_many(self):
        party = Party(1)
        for size in (0, 1, 7, 33, 39, 40, 500, 5000):
            for who in (1, "stranger"):
                party.relay.received(who, os.urandom(size), lambda answer: self.fail("answered junk"))
        party.relay.left("stranger")
        for number in range(40):
            party.relay.received(("x", number), b"junk", None)
        self.assertEqual(len(party.relay.players), r.MOST_PLAYERS)

    def test_a_game_that_takes_nothing_is_dropped(self):
        a, b = (party := Party(2)).games
        for _ in range(r.BACKLOG + 10):
            party.relay.unit(party.relay.players[1], 12, b"x" * 8)
        self.assertEqual(list(party.relay.players), [1])
