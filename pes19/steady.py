"""Match packets over a line that loses some of them or delivers them unevenly.

A match stands still while an input is missing, and the game asks for it again only after about
110 ms. Then it plays up to three times as fast until it has caught up. Worse, it plans with the
delay of the line plus four times its unevenness, so on a restless line all buttons react late.

So every packet is sent twice, the second time a little later, because losses come in groups
(RFC 7198 does the same for calls and television). If one is still missing, the other side asks
for a third. A match is a thin stream; even three times is less than a voice call with a picture.

Only on a direct line. A relay loses nothing, but it can't carry many packets a second: with two
copies they took 530 ms there and back through iroh's, with one 175 (measured).

    1 byte: 0x80 | copies the sender of this wants to get << 4 | which copy this is
    2 bytes: number of the packet
    the packet

A packet without this in front starts with a player's number, which is below 0x80.
"""
import struct
import time

HEAD = struct.Struct(">BH")
MARK = 0x80
AFTER = 0, 0.008, 0.025           # seconds until each copy is sent
WINDOW = 32                       # packets after which a missing one counts as lost
WORRIED = 20                      # seconds we ask for more copies after a loss
PAUSE = 5                         # seconds of silence that are no hiccup, but the end of a match


class Steady:
    """One direction each way: what we send to one PC, and what comes from there."""

    def __init__(self, send, deliver, later, clear=lambda: True, clock=time.perf_counter):
        self._send, self._deliver, self._later, self._clear, self._clock = send, deliver, later, clear, clock
        self.on = False                   # does the other side understand this?
        self.direct = False               # does the line go straight to the other PC?
        self._number, self.copies = 0, 2
        self._highest = self._settled = None
        self._seen, self._heard, self._trouble = set(), None, float("-inf")
        self.fresh()

    def fresh(self):
        """Start counting again."""
        self.came = self.late = self.missing = self.size = 0      # packets; those only a copy brought; those that never came; bytes
        self.longest = 0.0                                # seconds without a packet

    # --- to the other side ----------------------------------------------

    def send(self, packet):
        self._number = number = self._number + 1 & 0xFFFF
        self._copy(0, number, packet)
        for copy in range(1, self.copies if self.direct else 1):
            self._later(AFTER[copy], lambda copy=copy: self._clear() and self._copy(copy, number, packet))

    def _copy(self, copy, number, packet):
        want = 3 if self._clock() - self._trouble < WORRIED else 2
        self._send(HEAD.pack(MARK | want << 4 | copy, number) + packet)

    # --- from the other side --------------------------------------------

    def received(self, data):
        if len(data) <= HEAD.size:
            return
        kind, number = HEAD.unpack_from(data)
        self.copies = min(max(kind >> 4 & 7, 1), len(AFTER))
        if self._highest is None:
            self._highest = self._settled = number - 1
        number = self._highest + (number - self._highest + 0x8000 & 0xFFFF) - 0x8000        # it starts again at 65536
        if number <= self._settled or number in self._seen:
            return
        now = self._clock()
        if self._heard is not None and now - self._heard < PAUSE:
            self.longest = max(self.longest, now - self._heard)
        self._heard = now
        self._seen.add(number)
        self.came += 1
        self.size += len(data) - HEAD.size
        self.late += kind & 15 > 0
        self._highest = max(self._highest, number)
        while self._settled < self._highest - WINDOW:
            self._settled += 1
            if self._settled in self._seen:
                self._seen.remove(self._settled)
            else:
                self.missing += 1
                self._trouble = now
        self._deliver(data[HEAD.size:])


class Quality:
    """How a line did during a match, for the log and the setup program."""

    def __init__(self, steady):
        self.steady, self.way = steady, ""
        self.now, self.all = Tally(), Tally()

    def second(self, delay, relay=""):
        """Called once a second: milliseconds there and back, and the relay's name if there is no direct way."""
        self.now.delays.append(delay)
        self.now.relayed += bool(relay)
        self.way = relay

    def report(self):
        """What to say about the time since the last report, and about all of it."""
        s, now = self.steady, self.now
        now.came, now.late, now.missing, now.size, now.longest = s.came, s.late, s.missing, s.size, s.longest
        s.fresh()
        self.all.add(now)
        self.now = Tally()
        return now.told(self.way), self.all.told(self.way)


class Tally:
    def __init__(self):
        self.delays = []
        self.relayed = self.came = self.late = self.missing = self.size = self.longest = 0

    def add(self, other):
        for name in ("delays", "relayed", "came", "late", "missing", "size"):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        self.longest = max(self.longest, other.longest)

    def told(self, way):
        delays, sent = sorted(self.delays) or [0], self.came + self.missing
        return {"seconds": len(self.delays), "direct": not way, "relay": way, "relayed_seconds": self.relayed,
                "delay": delays[len(delays) // 2], "least": delays[0], "most": delays[-1], "packets": self.came,
                "bytes": round(self.size / self.came) if self.came else 0,
                "lost": round(100 * (self.late + self.missing) / sent, 1) if sent else 0.0, "saved": self.late,
                "missing": self.missing, "longest": round(1000 * self.longest)}


def sentence(told):
    way = "direct" if told["direct"] else f"through {told['relay']}"
    if 0 < told["relayed_seconds"] < told["seconds"]:
        way += f" ({told['relayed_seconds']} of {told['seconds']} seconds through a relay)"
    return (f"{way}, {told['delay']} ms there and back ({told['least']} to {told['most']}), {told['packets']} packets of "
            f"{told['bytes']} bytes in {told['seconds']} s, {told['lost']}% lost or late: {told['saved']} saved by a copy, "
            f"{told['missing']} missing; longest wait {told['longest']} ms")
