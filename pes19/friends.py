"""Who this PC is, who its friends are, and the code they give each other.

Every install makes itself a key once. Its public half is the PC's address on the
friend network (net.py), so it stays the same on any router and any IP address.
A code is that address plus a secret: whoever was given the code may join. After
the first time both sides remember each other and need no code any more.
"""
import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import secrets
import threading

PREFIX = "PES19-"
_CODE = re.compile(r"PES19-([A-Z2-7]{%d})(?![A-Z2-7])" % ((32 + 10 + 3) * 8 // 5))
MAX_FRIENDS = 50
MAX_NAME = 15                     # the longest name the game shows
KEY, SECRET = 32, 10


def _check(data):
    return hashlib.sha256(b"PES19 code" + data).digest()[:3]


def make_code(address, secret):
    data = address + secret
    return PREFIX + base64.b32encode(data + _check(data)).decode()


def read_code(text):
    """(address, secret) from the first code found anywhere in a text, or None."""
    match = _CODE.search(text) if isinstance(text, str) else None
    if not match:
        return None
    data = base64.b32decode(match[1])
    data, check = data[:-3], data[-3:]
    return (data[:KEY], data[KEY:]) if hmac.compare_digest(check, _check(data)) else None


def clean_name(name, fallback="Player"):
    """A name safe to show in the game, whatever another PC sent."""
    name = "".join(c for c in name if c.isprintable()).strip()[:MAX_NAME] if isinstance(name, str) else ""
    return name or fallback


def player_id(address):
    """The number the games know a player by. The same on every PC, so it comes from the key."""
    return int.from_bytes(hashlib.sha256(b"PES19 player" + address).digest()[:4], "big") >> 1 or 1


class Friends:
    """friends.json. The key and the secret in it are this PC's identity: never logged or sent."""

    def __init__(self, path, name="Player"):
        self.path, self._lock = path, threading.Lock()
        self.key, self.secret = secrets.token_bytes(KEY), secrets.token_bytes(SECRET)
        self.name, self.known = clean_name(name), {}
        if os.path.exists(path):
            self._load()
        else:
            self._save()

    def _load(self):
        with open(self.path, encoding="utf-8") as f:
            saved = json.load(f)
        self.key, self.secret = bytes.fromhex(saved["key"]), bytes.fromhex(saved["secret"])
        if len(self.key) != KEY or len(self.secret) != SECRET:
            raise ValueError("friends.json: wrong key length")
        self.name = clean_name(saved["name"])
        self.known = {bytes.fromhex(k): clean_name(v, "Friend") for k, v in saved["friends"].items()
                      if len(k) == 2 * KEY}

    def _save(self):
        with self._lock:
            with open(self.path + ".new", "w", encoding="utf-8") as f:
                json.dump({"name": self.name, "key": self.key.hex(), "secret": self.secret.hex(),
                           "friends": {k.hex(): v for k, v in self.known.items()}}, f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(self.path + ".new", self.path)

    def code(self, address):
        return make_code(address, self.secret)

    def rename(self, name):
        self.name = clean_name(name)
        self._save()

    def admits(self, address, secret):
        """May this PC join us? A friend from before, or someone who was given the code."""
        given = isinstance(secret, bytes) and hmac.compare_digest(secret, self.secret)
        return given or address in self.known

    def remember(self, address, name):
        name = clean_name(name, "Friend")
        if self.known.get(address) == name or address not in self.known and len(self.known) >= MAX_FRIENDS:
            return
        self.known[address] = name
        self._save()

    def forget(self, address):
        """Also changes the code, or the old one would let them straight back in."""
        if self.known.pop(address, None) is not None:
            self.secret = secrets.token_bytes(SECRET)
            self._save()
