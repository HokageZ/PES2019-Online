"""Direct traffic between games: match data and the tests before it, all UDP.

Games send these packets straight to each other's address. Between two homes that
rarely works, and it shows everyone's address to everyone. So for each friend the
game on this PC gets a stand-in: an address on this PC. What the game sends there
travels through the friend network and comes out of the stand-in for this player
on the friend's PC.
"""
import asyncio
import base64
import logging
import socket
import struct

log = logging.getLogger("pes19")
# Two games decide by their addresses which of them calls the other; the other one waits. Each game
# believes it has the address ME (the addon and stun.py see to that), and a friend stands below or
# above it depending on their player number. Then both sides agree on who calls.
HERE = "127.0.0.1"                # where the game really listens
ME, BELOW, ABOVE = "127.0.0.5", "127.0.0.1", "127.0.0.9"
HEAD = struct.Struct(">II")       # from player, to player
RELAY = 0                         # stands for the relay of the room both are in


def pack_address(host, port):
    """The game's own notation: port, two zero bytes, IPv4 address, six zero bytes."""
    data = struct.pack(">HH4s6x", port, 0, socket.inet_aton(host))
    return {"address_family": 1, "sa_data": base64.b64encode(data).decode()}


NOWHERE = {"address_family": 0, "sa_data": base64.b64encode(bytes(14)).decode()}


def port_of(address):
    """The port in the game's notation, or 0."""
    try:
        return struct.unpack_from(">H", base64.b64decode(address["sa_data"]))[0] if address["address_family"] == 1 else 0
    except (TypeError, KeyError, ValueError, struct.error):
        return 0


class Tunnel:
    def __init__(self, send):
        self.send = send          # called with a packet for another player's PC
        self.me, self.game = 0, None        # the player on this PC, and where their game listens
        self._places = {}         # other player -> _StandIn

    def address(self, player):
        """What the game on this PC is told about another player's address."""
        if player not in self._places:
            self._places[player] = _StandIn(self, player)
        place = pack_address(self._places[player].host, self._places[player].port)
        return {"host_addr": place, "reflexive_addr": place, "relayed_addr": NOWHERE}

    def place(self, sock, player):
        sock.bind((BELOW if player < self.me else ABOVE, 0))
        return sock.getsockname()

    def received(self, packet):
        """A packet for the game on this PC."""
        if len(packet) > HEAD.size and self.game:
            sender, _ = HEAD.unpack_from(packet)
            if sender in self._places:
                self._places[sender].deliver(packet[HEAD.size:], self.game)

    def forget(self, player=None):
        for number in [player] if player else list(self._places):
            if place := self._places.pop(number, None):
                place.close()


class _StandIn(asyncio.DatagramProtocol):
    def __init__(self, tunnel, player):
        self.tunnel, self.player, self.transport = tunnel, player, None
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        self._socket.setblocking(False)
        self.host, self.port = tunnel.place(self._socket, player)
        self._opening = asyncio.ensure_future(
            asyncio.get_running_loop().create_datagram_endpoint(lambda: self, sock=self._socket))

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, sender):
        if self.tunnel.game and sender[1] == self.tunnel.game[1]:          # nobody but the game
            self.tunnel.send(HEAD.pack(self.tunnel.me, self.player) + data)

    def error_received(self, error):                          # the game closed its port
        pass

    def deliver(self, data, game):
        if self.transport:
            self.transport.sendto(data, game)

    def close(self):
        if self.transport:
            self.transport.close()
        else:
            self._opening.cancel()
            self._socket.close()
