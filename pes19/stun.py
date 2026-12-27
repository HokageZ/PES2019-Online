"""The game's second server: tells a player how their connection looks from outside.

Before logging in, the game asks pes19-x64-stun.cs.konami.net (STUN, RFC 3489
and 5389, UDP). Without an answer it stops with "make sure your Network Settings
are configured correctly", CODE:FDDN580. It runs on each player's own PC. Its two
addresses let the game do the full set of tests, which need answers from another
address and another port.
"""
import asyncio
import ipaddress
import logging
import struct

log = logging.getLogger("pes19")
HOSTS, PORTS = ("127.0.0.1", "127.0.0.2"), (3478, 3479)
COOKIE = 0x2112A442
MAPPED, CHANGE, SOURCE, CHANGED, XOR_MAPPED, ORIGIN, OTHER = 1, 3, 4, 5, 0x20, 0x802B, 0x802C


def _address(kind, address, xor=0):
    ip, port = int(ipaddress.IPv4Address(address[0])) ^ xor, address[1] ^ xor >> 16
    return struct.pack(">HHBBHI", kind, 8, 0, 1, port, ip)


def read(data):
    """(transaction id, {attribute: value}) of a binding request, or None."""
    if len(data) < 20:
        return None
    kind, length = struct.unpack_from(">HH", data)
    if kind != 1 or length % 4 or length != len(data) - 20:
        return None
    found, at = {}, 20
    while at < len(data):
        name, size = struct.unpack_from(">HH", data, at)
        if at + 4 + size > len(data):
            return None
        found.setdefault(name, data[at + 4:at + 4 + size])
        at += 4 + size + -size % 4
    return data[4:20], found


def answer(transaction, client, source, other):
    modern = struct.unpack_from(">I", transaction)[0] == COOKIE
    body = _address(MAPPED, client) + _address(SOURCE, source) + _address(CHANGED, other)
    if modern:
        body += _address(XOR_MAPPED, client, COOKIE) + _address(ORIGIN, source) + _address(OTHER, other)
    return struct.pack(">HH", 0x0101, len(body)) + transaction + body


class Stun:
    """One socket for every address and port, so an answer can come from any of them."""

    def __init__(self, hosts=HOSTS, ports=PORTS, report=""):
        self.report = report              # the address the game believes it has; then it sees no router in between
        self.places = [(h, p) for h in hosts for p in ports]
        self.sockets = []

    async def start(self):
        loop = asyncio.get_running_loop()
        try:
            for number, place in enumerate(self.places):
                transport, _ = await loop.create_datagram_endpoint(lambda n=number: _Listener(self, n), local_addr=place)
                self.sockets.append(transport)
        except OSError:
            self.stop()
            raise
        self.places = [t.get_extra_info("sockname") for t in self.sockets]
        log.info("connection test server on %s", self.places)

    def stop(self):
        for transport in self.sockets:
            transport.close()
        self.sockets = []

    def received(self, number, data, client):
        request = read(data)
        log.debug("connection test from %s to %s: %s", client, self.places[number], data[:64].hex(" "))
        if request is None:
            return
        change = request[1].get(CHANGE, b"\0\0\0\0")[-1]
        sender = number ^ (2 if change & 4 else 0) ^ (1 if change & 2 else 0)     # another address, another port
        seen = (self.report or client[0], client[1])
        self.sockets[sender].sendto(answer(request[0], seen, self.places[sender], self.places[number ^ 3]), client)


class _Listener(asyncio.DatagramProtocol):
    def __init__(self, server, number):
        self.server, self.number = server, number

    def datagram_received(self, data, client):
        self.server.received(self.number, data, client)

    def error_received(self, error):                          # the asker closed its socket already
        pass
