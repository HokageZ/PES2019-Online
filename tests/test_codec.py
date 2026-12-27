import hashlib
import random
import struct
import unittest
import zlib

from cryptography.hazmat.decrepit.ciphers.algorithms import Blowfish
from cryptography.hazmat.primitives.ciphers import Cipher, modes

from pes19 import mpack, ncl


def seq():
    n = iter(range(1, 1 << 30))
    return lambda: next(n)


class Packets(unittest.TestCase):
    def test_nested_maps_are_packed_twice(self):
        # The real game crashed on a list of plain maps: each row must be raw bytes.
        row = {"svrtype": "MENU", "svrport": 10002}
        inner = mpack.pack(row)
        self.assertEqual(inner[0], 0x82)
        self.assertEqual(mpack.pack({"l": [row]}), b"\x81\xa1l\x91" + bytes([0xA0 | len(inner)]) + inner
                         if len(inner) < 32 else b"\x81\xa1l\x91\xda" + len(inner).to_bytes(2, "big") + inner)
        value = {"l": [row, {"pname": {"name": "x"}}], "empty": {}, "n": [1, 2], "raw": b"\x82\xff"}
        self.assertEqual(mpack.unpack(mpack.pack(value)), value)

    def test_packet_layout_built_by_hand(self):
        head = b"\x00\x10\x00\x0b\x00\x00\x00\x01"
        payload = b"\x00\x00\x00\x02\x00\x00\x00\x02\x00hi"
        plain = head + hashlib.md5(head + payload).digest() + payload
        wire = bytes(b ^ (0x5B, 0x9F, 0x2E, 0x64)[i % 4] for i, b in enumerate(plain))
        self.assertEqual(ncl.encode_message(b"hi", seq()), [wire])
        self.assertEqual(ncl.Decoder().feed(wire), [(b"hi", False)])

    def test_blowfish_published_vector(self):
        enc = Cipher(Blowfish(bytes.fromhex("0123456789abcdef")), modes.ECB()).encryptor()
        self.assertEqual(enc.update(bytes.fromhex("1111111111111111")).hex(), "61f9c3802281b096")

    def test_sizes_and_split_delivery(self):
        for n in (0, 1, 999, 1000, 1001, 2000, 2001, 50000):
            for encrypted in (False, True):
                data = random.Random(n).randbytes(n)
                packets = ncl.encode_message(data, seq(), encrypted)
                self.assertTrue(all(len(p) <= 24 + ncl.MAX_PAYLOAD for p in packets))
                wire, dec, got = b"".join(packets), ncl.Decoder(), []
                for i in range(0, len(wire), 777):
                    got += dec.feed(wire[i:i + 777])
                self.assertEqual(got, [(data, encrypted)])

    def test_compressed_message(self):
        raw = b"pes" * 500
        z = zlib.compress(raw)
        body = struct.pack(">IIB", len(z), len(raw), 1) + z
        self.assertEqual(ncl.Decoder().feed(ncl.build_packet(0x10, body, 1)), [(raw, False)])

    def test_rejects_bad_input(self):
        good = bytearray(ncl.encode_message(b"hello", seq())[0])
        good[-1] ^= 1
        bomb = zlib.compress(bytes(5_000_000))
        cases = {
            "checksum": bytes(good),
            "bomb": ncl.build_packet(0x10, struct.pack(">IIB", 900, 100, 1) + bomb[:900], 1),
            "huge claim": ncl.build_packet(0x20, struct.pack(">IIIB", 1 << 30, 1, 1, 0) + b"x", 1),
            "orphan fragment": ncl.build_packet(0x21, struct.pack(">I", 1) + b"x", 1),
            "unknown kind": ncl.build_packet(0x1060, b"x" * 16, 1),
            "short": ncl.build_packet(0x10, b"\0", 1),
        }
        for name, wire in cases.items():
            with self.subTest(name), self.assertRaises(ncl.ProtocolError):
                ncl.Decoder().feed(wire)

    def test_random_input_only_raises_protocol_errors(self):
        rng = random.Random(19)
        for _ in range(4000):
            kind = rng.choice(list(ncl.KINDS))
            wire = ncl.build_packet(kind, rng.randbytes(rng.randrange(64)), 1)
            try:
                for raw, _enc in ncl.Decoder().feed(wire):
                    mpack.unpack(raw)
            except (ncl.ProtocolError, mpack.MsgpackError):
                pass
            try:
                mpack.unpack(rng.randbytes(rng.randrange(40)))
            except mpack.MsgpackError:
                pass


class OldMsgpack(unittest.TestCase):
    def test_strings_never_use_new_types(self):
        self.assertEqual(mpack.pack("a" * 31)[0], 0xBF)
        self.assertEqual(mpack.pack("a" * 32)[:3], b"\xda\x00\x20")     # not 0xd9
        self.assertEqual(mpack.pack(b"\xff")[0], 0xA1)                  # not 0xc4

    def test_known_bytes(self):
        self.assertEqual(mpack.pack({"a": 1, "b": [True, None, -1]}), bytes.fromhex("82a16101a16293c3c0ff"))

    def test_round_trip(self):
        for v in (0, 127, 128, 255, 256, 65535, 65536, 2**32, 2**64 - 1, -1, -32, -33, -128, -129,
                  -32769, -2**31 - 1, 1.5, "", "é", "x" * 70000, b"\xff\xfe", list(range(20)),
                  {str(i): i for i in range(20)}):
            self.assertEqual(mpack.unpack(mpack.pack(v)), v)


class RealFingerprint(unittest.TestCase):
    """What a real PES 2019 1.02.00 / data pack 2.00 sent for the challenge 00..0f."""

    def test_formula(self):
        from pes19.stock import StockRule
        sent = "v5NOpVi2M+Qm2xtiXT5wiw==", "FR/KOhxvOX003zcKzdNNiw=="
        sums = "24C8D9FE0838252C24151AF3923DCB6B", "56C48200D873583359F8254017F339E1"
        rule = StockRule(bytes(range(16)), [StockRule.candidate(*sent)])
        self.assertTrue(rule.login_ok(*sent) and rule.sums_ok(*sums))
        self.assertFalse(rule.sums_ok(*(s.lower() for s in sums)))


if __name__ == "__main__":
    unittest.main()
