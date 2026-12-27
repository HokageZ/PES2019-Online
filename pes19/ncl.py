"""NCL wire format, as read from PES2019.exe. See docs/PROTOCOL.md.

packet  = XOR(kind:u16 | length:u16 | sequence:u32 | md5:16 | payload)
md5     = MD5(first 8 header bytes + payload)     (all integers big-endian)
message = one packet (kind x0), or first / middle / last fragments
"""
import hashlib
import hmac
import struct
import zlib

from cryptography.hazmat.decrepit.ciphers.algorithms import Blowfish
from cryptography.hazmat.primitives.ciphers import Cipher, modes

XOR_KEY = bytes.fromhex("5b9f2e64")
HEADER = struct.Struct(">HHI16s")
MAX_PAYLOAD = 0x410
CHUNK = 1000                      # leaves room for fragment header + padding
MAX_MESSAGE = 1 << 20

# Key the client installs for itself when online mode starts. It ships in every
# copy of the game, so this hides traffic from nobody: treat it as plain text.
DEFAULT_KEY = bytes.fromhex(
    "d8890af066c96b40d701aefc436ff9fec98998167a74483d3914730c5c01c03c"
    "e28e86e589c4a185f8540651d2eca36b5c1a40eec5e9daae")

SINGLE, FIRST, MIDDLE, LAST = "single", "first", "middle", "last"
KINDS = {0x10: (SINGLE, False), 0x20: (FIRST, False), 0x21: (MIDDLE, False), 0x22: (LAST, False),
         0x60: (SINGLE, True), 0x70: (FIRST, True), 0x71: (MIDDLE, True), 0x72: (LAST, True)}
_KIND_OF = {v: k for k, v in KINDS.items()}


class ProtocolError(ValueError):
    pass


def xor(data):
    n = len(data)
    key = (XOR_KEY * (n // 4 + 1))[:n]
    return (int.from_bytes(data, "big") ^ int.from_bytes(key, "big")).to_bytes(n, "big")


def _blowfish(key):
    return Cipher(Blowfish(key), modes.ECB())


def encrypt(data, key=DEFAULT_KEY):
    pad = -len(data) % 8
    enc = _blowfish(key).encryptor()
    return enc.update(data + bytes(pad)) + enc.finalize()


def decrypt(data, key=DEFAULT_KEY):
    if len(data) % 8:
        raise ProtocolError("encrypted payload is not a multiple of 8 bytes")
    dec = _blowfish(key).decryptor()
    return dec.update(data) + dec.finalize()


def build_packet(kind, payload, sequence):
    if len(payload) > MAX_PAYLOAD:
        raise ProtocolError("payload too large")
    head = struct.pack(">HHI", kind, len(payload), sequence & 0xFFFFFFFF)
    return xor(head + hashlib.md5(head + payload).digest() + payload)


def encode_message(data, next_sequence, encrypted=False):
    """Turn message bytes into a list of ready-to-send packets."""
    chunks = [data[i:i + CHUNK] for i in range(0, len(data), CHUNK)] or [b""]
    packets = []
    for i, chunk in enumerate(chunks):
        # chunk size, original size, "compressed" flag (we never compress)
        body = struct.pack(">IIB", len(chunk), len(data), 0) + chunk
        if len(chunks) == 1:
            part = SINGLE
        elif i == 0:
            part, body = FIRST, struct.pack(">I", len(data)) + body
        else:
            part = LAST if i == len(chunks) - 1 else MIDDLE
            body = struct.pack(">I", len(chunk)) + chunk
        if encrypted:
            body = encrypt(body)
        packets.append(build_packet(_KIND_OF[part, encrypted], body, next_sequence()))
    return packets


class Decoder:
    """Feed it TCP bytes, get back (message bytes, was_encrypted) pairs."""

    def __init__(self, key=DEFAULT_KEY):
        self.key = key
        self._buf = bytearray()
        self._parts = None        # None, or [bytearray, total, original, compressed]

    def feed(self, data):
        self._buf += data
        messages = []
        while len(self._buf) >= HEADER.size:
            kind, length, _seq, digest = HEADER.unpack(xor(bytes(self._buf[:HEADER.size])))
            if length > MAX_PAYLOAD:
                raise ProtocolError(f"packet claims {length} payload bytes")
            end = HEADER.size + length
            if len(self._buf) < end:
                break
            plain = xor(bytes(self._buf[:end]))
            del self._buf[:end]
            payload = plain[HEADER.size:]
            if not hmac.compare_digest(hashlib.md5(plain[:8] + payload).digest(), digest):
                raise ProtocolError("checksum mismatch")
            if kind not in KINDS:
                if length == 0:
                    continue      # bodiless control packet, e.g. a keep-alive
                raise ProtocolError(f"unsupported packet kind 0x{kind:04x}")
            part, encrypted = KINDS[kind]
            message = self._assemble(part, decrypt(payload, self.key) if encrypted else payload)
            if message is not None:
                messages.append((message, encrypted))
        return messages

    def _assemble(self, part, body):
        total = None
        try:
            if part == FIRST:
                (total,), body = struct.unpack_from(">I", body), body[4:]
            if part in (SINGLE, FIRST):
                size, original, compressed = struct.unpack_from(">IIB", body)
                body = body[9:]
            else:
                (size,), body = struct.unpack_from(">I", body), body[4:]
        except struct.error:
            raise ProtocolError("message header is truncated") from None
        if size > len(body):
            raise ProtocolError("chunk is longer than its packet")
        chunk = body[:size]

        if part == SINGLE:
            return self._finish(chunk, original, compressed)
        if part == FIRST:
            if total > MAX_MESSAGE:
                raise ProtocolError("message too large")
            self._parts = [bytearray(chunk), total, original, compressed]
        else:
            if self._parts is None:
                raise ProtocolError("fragment without a first fragment")
            self._parts[0] += chunk
        if len(self._parts[0]) > self._parts[1]:
            raise ProtocolError("fragments exceed the announced size")
        if part != LAST:
            return None
        data, total, original, compressed = self._parts
        self._parts = None
        if len(data) != total:
            raise ProtocolError("message ended early")
        return self._finish(bytes(data), original, compressed)

    @staticmethod
    def _finish(data, original, compressed):
        if not compressed:
            return data
        if original > MAX_MESSAGE:
            raise ProtocolError("message too large")
        z = zlib.decompressobj()
        try:
            out = z.decompress(data, original + 1)
        except zlib.error as e:
            raise ProtocolError(f"bad compressed data: {e}") from None
        if len(out) != original:
            raise ProtocolError("decompressed size mismatch")
        return out
