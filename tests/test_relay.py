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

    def close(self, *channels):
        for channel in channels:
            self.stream(1).write(bytes((0x40, channel)))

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


class Match(Party):
    """Games that play: a frame when everybody's input for it is there, and with it one new input of their own."""

    def __init__(self, ways, loss=0.0):
        super().__init__(len(ways), loss)
        self.ways = ways                             # seconds from each game to the relay
        for i, game in enumerate(self.games):
            twice = r.Twice()
            game.send = lambda p, i=i, twice=twice: self.travel(i, lambda data=twice.pack(p): self.arrive(i, twice.unpack(data)))
            game.played, game.log, game.queues = 0, [], [[] for _ in ways]
            game.sent = game.back = game.told = 0
            for _ in range(r.LEAD):
                self.move(game, b"\xfa")

    @staticmethod
    def move(game, unit):
        game.say(9, unit)
        game.sent += 1

    def arrive(self, i, packets):
        for packet in packets:
            self.relay.received(i + 1, packet, lambda a: self.travel(i, lambda: self.games[i].received(a)))

    def travel(self, i, arrive):
        if self.lucky():
            self.clock.later(self.ways[i] * self.random.uniform(1, 1.2), arrive) if self.ways[i] else arrive()

    def play(self, seconds):
        """Each game's frames per second."""
        before, packets = [g.played for g in self.games], 0
        for step in range(round(seconds * 60)):
            for i, game in enumerate(self.games):
                for told in game.got.pop(13, []):
                    assert len(told) == 1 and told[0] & 0xF0 == 0x80
                    game.told += told[0] & 15
                for unit in game.got.pop(9, []):
                    game.queues[(unit[0] >> 3) - 1].append(unit[1:])
                    game.back += unit[0] >> 3 == i + 1
                assert game.back <= game.sent + game.told, "inputs came back that the game knows nothing of"
                if all(game.queues):
                    game.log.append(tuple(q.pop(0) for q in game.queues))
                    game.played += 1
                    self.move(game, bytes((0xD0, i, game.played & 255)) if game.played % 20 == 0 else b"\xfa")
                game.tick()
            self.clock.pass_(1 / 60)
        return [(g.played - b) / seconds for g, b in zip(self.games, before)]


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


    def test_a_lost_packet_comes_with_the_next_one(self):
        a, b = r.Twice(), r.Twice()
        packets = [bytes([i]) * 50 for i in range(9)]
        sent = [a.pack(p) for p in packets]
        self.assertEqual([p for i, data in enumerate(sent) if i not in (0, 3, 6) for p in b.unpack(data)], packets)
        self.assertEqual(b.unpack(sent[8]), [])                                      # nothing arrives twice
        late = r.Twice()
        self.assertEqual([p for i in (1, 0, 3, 2) for p in late.unpack(sent[i])], [packets[i] for i in (0, 1, 2, 3)])
        self.assertEqual([len(late.unpack(late.pack(b"key?"))) for _ in range(3)], [1, 1, 1])       # asked until answered
        big = r.Twice()
        big.pack(bytes(600))
        self.assertLess(len(big.pack(bytes(600))), 700)
        for junk in (b"", b"\0", b"\xff\xff", b"\0\0", os.urandom(30)):
            late.unpack(junk)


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


class Distance(unittest.TestCase):
    """The games wait for each other in every frame. That must not cost speed when the players are far apart."""

    def check(self, ways, loss=0.0, least=57):
        match = Match(ways, loss)
        match.play(3)
        self.assertGreater(min(match.play(10)), least)
        length = min(len(g.log) for g in match.games)
        self.assertTrue(all(g.log[:length] == match.games[0].log[:length] for g in match.games))
        return match, [p.extra for p in match.relay.players.values()]

    def test_the_match_keeps_its_speed(self):
        self.assertLessEqual(self.check([0, 0])[1][0], 2)
        extra = self.check([0, 0.05])[1]
        self.assertLess(extra[0], extra[1])                    # only who is far away gets a delay
        self.assertLess(extra[1], 11)                          # 100 to 120 ms there and back are 6 to 7 frames
        self.check([0, 0.02, 0.06, 0.12])

    def test_a_full_room(self):
        self.check([0, 0.1] + [0.03] * 8)

    def test_a_second_match_in_the_same_room(self):
        match, extra = self.check([0, 0.05])
        for _ in range(60):                                    # the match is over; what is under way arrives
            for game in match.games:
                game.tick()
            match.clock.pass_(1 / 60)
        for game in match.games:
            game.got.pop(9, None)
            game.queues = [[] for _ in match.games]
            game.say(r.CHANNELS, bytes((0x40, 9, 0x80, 9)))
            game.sent = game.back = game.told = 0
            for _ in range(r.LEAD):
                match.move(game, b"\xfa")
        match.play(3)
        self.assertGreater(min(match.play(5)), 57)

    def test_with_packets_lost(self):
        self.check([0, 0.05, 0.08], loss=0.03)

    def test_a_short_trouble_adds_no_delay(self):
        match, extra = self.check([0, 0.06])
        for _ in range(4):
            match.ways = [0, 0.25]
            match.play(0.3)
            match.ways = [0, 0.06]
            match.play(5)
        self.assertLessEqual(match.relay.players[2].extra, extra[1] + 1)
        self.assertGreater(min(match.play(5)), 57)

    def test_a_line_that_stays_longer_gets_more(self):
        match, extra = self.check([0, 0.03])
        match.ways = [0, 0.1]
        match.play(6)
        self.assertGreater(match.relay.players[2].extra, extra[1] + 5)
        self.assertGreater(min(match.play(5)), 57)

    def test_a_game_that_still_loads_gets_no_delay_for_it(self):
        match = Match([0, 0.05])
        match.ways = [0, 0.5]                                  # it answers late, for its first inputs only
        match.play(1)
        match.ways = [0, 0.05]
        match.play(10)
        self.assertLess(match.relay.players[2].extra, 11)
        self.assertGreater(min(match.play(5)), 57)

    def test_games_that_open_their_channels_at_different_moments(self):
        """As the real ones do: one of them has sent its first units before the other listens."""
        party = Party(2)
        a, b = party.games
        for match in range(3):
            for game in (a, b):
                game.close(9, 10, 12)
            party.run(0.3)
            a.say(9, b"late")                                  # nobody listens, and the match is over
            party.run(0.1)
            for game in (a, b):
                game.got = {}
            a.open(9, 10, 12)
            a.close(9, 10, 12)
            a.open(9, 10, 12)
            for channel in (9, 10, 12):
                a.say(channel, b"1")
            party.run(0.2)
            self.assertEqual((a.got[9][-1], b.got.get(9), b.got.get(10)), (b"\x081", None, None))
            a.say(9, b"2")
            b.open(9, 10, 12)
            b.say(9, b"1")
            a.say(9, b"3")
            party.run(0.3)
            self.assertEqual([u for u in b.got[9] if u[0] == 8], [b"\x081", b"\x082", b"\x083"])
            self.assertEqual((b.got[10], b.got[12]), ([b"\x40\x101"], [b"\x40\x101"]))
            self.assertEqual([u for u in a.got[9] if u[0] == 16], [b"\x101"])

    def test_only_quiet_frames_are_repeated(self):
        match, _ = self.check([0, 0.1])
        moves = [frame[1] for frame in match.games[0].log if frame[1] != r.SAME]
        self.assertEqual([m[2] for m in moves], [n * 20 & 255 for n in range(1, len(moves) + 1)])
