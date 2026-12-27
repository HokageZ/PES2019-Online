"""Match packets on lines that lose, delay and swap them, on a clock that only the test moves."""
import heapq
import itertools
import random
import unittest

from pes19.steady import HEAD, MARK, PAUSE, WORRIED, Quality, Steady, sentence


class World:
    """Time, and what will happen in it."""

    def __init__(self):
        self.now, self._plans, self._order = 0.0, [], itertools.count()

    def later(self, wait, call):
        heapq.heappush(self._plans, (self.now + wait, next(self._order), call))

    def run(self, seconds):
        end = self.now + seconds
        while self._plans and self._plans[0][0] <= end:
            self.now, _, call = heapq.heappop(self._plans)
            call()
        self.now = end


class Line:
    """One way of a line: `loss` of the packets go missing alone, and `bursts` times a second everything for `burst` seconds."""

    def __init__(self, world, chance, delay=0.03, sway=0.0, loss=0.0, bursts=0.0, burst=0.02):
        self.world, self.chance, self.delay, self.sway, self.loss = world, chance, delay, sway, loss
        self.bursts, self.burst, self._down = bursts, burst, (-1.0, -1.0)
        self.sent = 0

    def carry(self, data, arrive):
        self.sent += 1
        now = self.world.now
        while self.bursts and now > self._down[1]:
            start = max(self._down[1], 0) + self.chance.expovariate(self.bursts)
            self._down = start, start + self.burst
        if self.chance.random() < self.loss or self._down[0] <= now <= self._down[1]:
            return
        self.world.later(self.delay + self.chance.expovariate(1 / self.sway) if self.sway else self.delay, lambda: arrive(data))


def pair(world, line, back=None):
    """Two ends; the packets that arrive at the second one."""
    got, ends = [], []
    ends.append(Steady(lambda d: line.carry(d, lambda x: ends[1].received(x)), lambda p: None, world.later, clock=lambda: world.now))
    ends.append(Steady(lambda d: (back or line).carry(d, lambda x: ends[0].received(x)), got.append, world.later, clock=lambda: world.now))
    ends[0].direct = ends[1].direct = True
    return *ends, got


class SteadyLine(unittest.TestCase):
    def stream(self, count=6000, **line):
        world, chance = World(), random.Random(5)
        way = Line(world, chance, **line)
        a, b, got = pair(world, way, Line(world, chance))
        sent = [i.to_bytes(4, "big") * 10 for i in range(count)]
        for packet in sent:
            a.send(packet)
            b.send(b"from the other game")
            world.run(1 / 60)
        world.run(1)
        return a, b, got, sent, way

    def test_a_good_line(self):
        a, b, got, sent, way = self.stream(300)
        self.assertEqual(got, sent)                            # each one once and in order
        self.assertEqual((b.came, b.late, b.missing), (300, 0, 0))
        self.assertEqual(way.sent, 600)

    def test_single_losses(self):
        a, b, got, sent, way = self.stream(loss=0.05)
        self.assertEqual(len(got), len(set(got)))
        self.assertGreater(len(got), 0.998 * len(sent))         # 5% without the copies
        self.assertAlmostEqual((b.late + b.missing) / 6000, 0.05, delta=0.01)
        self.assertEqual(b.came + b.missing, 6000)

    def test_losses_in_groups(self):
        a, b, got, sent, way = self.stream(bursts=1, burst=0.015)
        plain = Line(World(), random.Random(5), bursts=1, burst=0.015)
        arrived = []
        for packet in sent:
            plain.carry(packet, arrived.append)
            plain.world.run(1 / 60)
        self.assertGreater(len(sent) - len(arrived), 5 * (len(sent) - len(got)))

    def test_a_third_copy_only_on_a_bad_line(self):
        world, dead = World(), []
        line = Line(world, random.Random(1))
        a, b, got = pair(world, line)
        def play(seconds):
            before = line.sent
            for _ in range(60 * seconds):
                a.send(b"input of a")
                b.send(b"input of b")
                world.run(1 / 60)
            return round((line.sent - before) / (120 * seconds), 1)
        self.assertEqual(play(5), 2)
        line.loss = 1.0
        play(1)                                                # nothing arrives for a second
        line.loss = 0.0
        play(1)
        self.assertEqual(play(5), 3)
        play(WORRIED)
        self.assertEqual(play(5), 2)

    def test_numbers_start_again(self):
        world = World()
        a, b, got = pair(world, Line(world, random.Random(1)))
        a._number = 0xFFF0
        for i in range(40):
            a.send(bytes([i]))
            world.run(1 / 60)
        world.run(1)
        self.assertEqual(got, [bytes([i]) for i in range(40)])

    def test_what_comes_from_outside(self):
        world, got = World(), []
        b = Steady(None, got.append, world.later, clock=lambda: world.now)
        for data in (b"", b"\x80", HEAD.pack(MARK, 1), HEAD.pack(0xFF, 7) + b"x", HEAD.pack(MARK, 7) + b"x"):
            b.received(data)
        self.assertEqual(got, [b"x"])
        self.assertEqual(b.copies, 1)

    def test_no_copies_while_something_waits(self):
        world, sent, clear = World(), [], [False]
        a = Steady(sent.append, None, world.later, lambda: clear[0], lambda: world.now)
        a.direct = True
        a.send(b"one")
        world.run(1)
        clear[0] = True
        a.send(b"two")
        world.run(1)
        self.assertEqual([d[HEAD.size:] for d in sent], [b"one", b"two", b"two"])
        a.direct = False                                       # through a relay
        a.send(b"three")
        world.run(1)
        self.assertEqual(sent[-1][HEAD.size:], b"three")
        self.assertEqual(len(sent), 4)

    def test_the_report(self):
        a, b, got, sent, way = self.stream(600, loss=0.05)
        quality = Quality(b)
        for ms in (40, 42, 90):
            quality.second(ms, "euc1-1" if ms == 90 else "")
        told, whole = quality.report()
        self.assertEqual(told, whole)
        self.assertEqual((told["delay"], told["least"], told["most"], told["relayed_seconds"]), (42, 40, 90, 1))
        self.assertEqual(told["packets"], len(got))
        self.assertLess(told["longest"], 60)
        self.assertIn("through euc1-1 (1 of 3 seconds through a relay), 42 ms there and back (40 to 90)", sentence(told))
        self.assertEqual((told["bytes"], quality.now.came), (40, 0))
        for i in range(30):
            b.received(HEAD.pack(MARK, b._highest + 1) + b"more")
        quality.second(50)
        now, both = quality.report()
        self.assertEqual((now["packets"], both["packets"], both["seconds"], now["delay"]), (30, told["packets"] + 30, 4, 50))
        self.assertIn("direct" , sentence({**told, "direct": True, "relayed_seconds": 0}))

    def test_a_pause_between_matches_is_no_hiccup(self):
        world = World()
        a, b, got = pair(world, Line(world, random.Random(1)))
        a.send(b"end of the first match")
        world.run(PAUSE + 1)
        a.send(b"start of the second")
        world.run(1)
        self.assertEqual((len(got), b.longest), (2, 0))


if __name__ == "__main__":
    unittest.main()
