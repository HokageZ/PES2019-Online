"""Which friends are online, and what they are doing. Asked of their PCs directly: there is no central list."""
import asyncio
import logging
import time
from dataclasses import dataclass, field

from . import RULES

log = logging.getLogger("pes19")
OFFLINE, ONLINE, HOSTING, PLAYING = "OFFLINE", "ONLINE", "HOSTING", "PLAYING"
OLDER, NEWER = "NEEDS UPDATE", "YOU NEED UPDATE"  # online with a version that can't play ours
ORDER = HOSTING, ONLINE, PLAYING, OLDER, NEWER, OFFLINE       # as in the list: first those you can join
FRESH, AGAIN = 10, 25                             # seconds an answer counts as current; seconds between rounds


@dataclass
class State:
    state: str = OFFLINE
    players: int = 0                  # in their room, and how many fit
    size: int = 0
    team: bool = False                # is it a team room
    when: float = field(default_factory=time.monotonic)


def number(value, most=99):
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= most else 0


class Presence:
    def __init__(self, friends, dial, on_change=lambda: None):
        self.friends, self.dial, self.on_change, self.rules = friends, dial, on_change, RULES
        self.states, self._asking = {}, {}

    def of(self, address):
        return self.states.get(address) or State(when=float("-inf"))

    def listed(self):
        """[(address, name, State)], first those you can join."""
        rows = [(a, name, self.of(a)) for a, name in self.friends.known.items()]
        return sorted(rows, key=lambda row: (ORDER.index(row[2].state), row[1].casefold()))

    def version(self, message):
        """Can the PC that sent this play with us? None if so, or OLDER or NEWER. Up to 0.2.0 they did not say."""
        theirs = number(message.get("rules")) or 1
        return None if theirs == self.rules else OLDER if theirs < self.rules else NEWER

    def join_team(self):
        """Is there nobody to join but friends with a team room?"""
        hosting = [s.team for a, s in self.states.items() if s.state == HOSTING and a in self.friends.known]
        return bool(hosting) and all(hosting)

    async def ask(self, address, timeout=10):
        """One question to one PC. No answer means offline."""
        state = State()
        try:
            async with asyncio.timeout(timeout):
                channel = await self.dial(address, timeout)
                try:
                    channel.send({"msgid": "STATUS", "name": self.friends.name, "secret": self.friends.secret_of(address).hex()})
                    reply = await channel.receive()
                finally:
                    channel.close()
            if reply and reply.get("result") == "NOERR":
                self.friends.remember(address, reply.get("name"))
                state = State(reply.get("state") if reply.get("state") in ORDER else ONLINE,
                              number(reply.get("players")), number(reply.get("size")), reply.get("team") is True)
                if other := self.version(reply):
                    state = State(other)
        except (ConnectionError, TimeoutError):
            pass
        state.when = time.monotonic()
        if address in self.friends.known:
            old = self.of(address)
            changed = (old.state, old.team) != (state.state, state.team)
            self.states[address] = state
            if changed:
                self.on_change()
        return state

    async def refresh(self, wait=None, fresh=FRESH):
        """Ask everyone whose answer is old. Come back after `wait` seconds even if some still think."""
        for address in list(self.friends.known):
            if address not in self._asking and time.monotonic() - self.of(address).when > fresh:
                self._asking[address] = task = asyncio.create_task(self.ask(address))
                task.add_done_callback(lambda _, a=address: self._asking.pop(a, None))
        if self._asking:
            await asyncio.wait(list(self._asking.values()), timeout=wait)

    async def run(self, busy=lambda: False):
        """Keep the list current, except during a match."""
        while True:
            if not busy():
                await self.refresh(fresh=AGAIN)
            await asyncio.sleep(1)

    def stop(self):
        for task in list(self._asking.values()):
            task.cancel()
