"""Stock-players-only rule.

At login the game sends two fingerprints of the database it has loaded:

    player_hash = MD5(challenge + b64decode(player_sum)[:16])   every player's stats
    entry_hash  = MD5(challenge + b64decode(entry_sum)[:16])    the squad lists

player_sum / entry_sum are 32 hex digits in capitals; base64-decoding them is the
game's own odd step, confirmed with the real game. The challenge comes from us. It
is always the same, because the sums themselves first appear later: with a fixed
one a clean install can be fingerprinted at login. CMD_CHECK_CHEAT, on the way into
the lobbies, then sends the plain sums, which we salt and compare the same way.

Limits: the sums are additive and the client computes them. This catches edited
and mismatched databases; it cannot stop someone who patches the game itself.
"""
import base64
import binascii
import hashlib
import hmac
import re

_HEX32 = re.compile(r"[0-9a-f]{32}")


def salted(checksum, challenge):
    return hashlib.md5(challenge + base64.b64decode(checksum)[:16]).digest()


def _digest(value):
    """Hash fields arrive as base64 text, possibly with line breaks as the game's
    encoder can add them; accept 16 raw bytes as well."""
    if isinstance(value, str):
        try:
            value = base64.b64decode(value.replace("\r", "").replace("\n", ""), validate=True)
        except (binascii.Error, ValueError):
            return None
    return value if isinstance(value, bytes) and len(value) == 16 else None


class StockRule:
    def __init__(self, challenge, approved=()):
        self.challenge = challenge
        if len(challenge) != 16:
            raise ValueError("stock challenge must be 16 bytes")
        self.approved = []
        for entry in approved:
            pair = entry["player_hash"].lower(), entry["entry_hash"].lower()
            if not all(_HEX32.fullmatch(x) for x in pair):
                raise ValueError("stock entry: hashes must be 32 hex digits")
            self.approved.append(tuple(bytes.fromhex(x) for x in pair))

    def _ok(self, player, entry):
        if player is None or entry is None:
            return False
        return any(hmac.compare_digest(player, p) & hmac.compare_digest(entry, e) for p, e in self.approved)

    def login_ok(self, player_hash, entry_hash):
        return self._ok(_digest(player_hash), _digest(entry_hash))

    def sums_ok(self, player_sum, entry_sum):
        sums = str(player_sum), str(entry_sum)                # as sent: their case matters to salted()
        if not all(_HEX32.fullmatch(s.lower()) for s in sums):
            return False
        return self._ok(*(salted(s, self.challenge) for s in sums))

    @staticmethod
    def candidate(player_hash, entry_hash):
        """The entry that would approve this database, or None."""
        player, entry = _digest(player_hash), _digest(entry_hash)
        if player is None or entry is None:
            return None
        return {"player_hash": player.hex(), "entry_hash": entry.hex()}
