"""Who this PC is, who its friends are, and the code they give each other.

Every install makes itself a key once. Its public half is the PC's address on the
friend network (net.py), so it stays the same on any router and any IP address.
A code is that address plus a secret: whoever was given the code may join. It is saved
when it is first used. After the first contact both sides know each other's name and
need no code any more.
"""
import base64
import binascii
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import threading

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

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


def my_address(key):
    """Our own place on the friend network: the public half of the key."""
    return Ed25519PrivateKey.from_private_bytes(key).public_key().public_bytes_raw()


def friends_file(old_folder=""):
    """One list per Windows user, for the game and the setup window alike, and it survives an uninstall.
    Version 0.1 kept it in the game folder: old_folder."""
    folder = os.environ.get("PES19_PROFILE") or os.path.join(os.environ["APPDATA"], "PES19 Online")
    os.makedirs(folder, exist_ok=True)
    path, old = os.path.join(folder, "friends.json"), os.path.join(old_folder, "friends.json")
    if old_folder and os.path.exists(old) and not os.path.exists(path):
        shutil.copyfile(old, path + ".new")
        os.replace(path + ".new", path)
    return path


def open_friends(path, name=""):
    return Friends(path, name or getpass.getuser())


def player_id(address):
    """The number the games know a player by. The same on every PC, so it comes from the key."""
    return int.from_bytes(hashlib.sha256(b"PES19 player" + address).digest()[:4], "big") >> 1 or 1


class Friends:
    """friends.json. The key and the secret in it are this PC's identity: never logged or sent."""

    def __init__(self, path, name="Player"):
        self.path, self._lock = path, threading.Lock()
        self.key, self.secret = secrets.token_bytes(KEY), secrets.token_bytes(SECRET)
        self.name, self.known = clean_name(name), {}
        self.updates = True                      # may the mod install new versions by itself?
        self.codes, self.removed = {}, set()     # secrets from friends' codes; who may not come back by themselves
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
        self.codes = {bytes.fromhex(k): bytes.fromhex(v) for k, v in saved.get("codes", {}).items()}
        self.removed = {bytes.fromhex(k) for k in saved.get("removed", [])}
        self.updates = saved.get("updates") is not False

    def _save(self):
        with self._lock:
            with open(self.path + ".new", "w", encoding="utf-8") as f:
                json.dump({"name": self.name, "key": self.key.hex(), "secret": self.secret.hex(),
                           "friends": {k.hex(): v for k, v in self.known.items()},
                           "codes": {k.hex(): v.hex() for k, v in self.codes.items()},
                           "removed": [k.hex() for k in self.removed], "updates": self.updates}, f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(self.path + ".new", self.path)

    def code(self, address):
        return make_code(address, self.secret)

    def rename(self, name):
        self.name = clean_name(name)
        self._save()

    def allow_updates(self, yes):
        self.updates = yes
        self._save()

    def admits(self, address, secret):
        """May this PC join us? A friend from before, or someone who was given the code."""
        given = isinstance(secret, bytes) and hmac.compare_digest(secret, self.secret)
        return address in self.known or given and address not in self.removed

    def secret_of(self, address):
        """What opens that friend's door, if they do not know us yet."""
        return self.codes.get(address, b"")

    def add(self, address, secret):
        """Save a friend's code. True if they are new; their name comes with their first answer."""
        new = address not in self.known
        if new and len(self.known) >= MAX_FRIENDS:
            return False
        if new or self.codes.get(address) != secret:
            self.known.setdefault(address, "New " + make_code(address, secret)[len(PREFIX):][:4])
            self.codes[address] = secret
            self.removed.discard(address)
            self._save()
        return new

    def remember(self, address, name):
        name = clean_name(name, "Friend")
        if self.known.get(address) == name or address not in self.known and len(self.known) >= MAX_FRIENDS:
            return
        self.known[address] = name
        self._save()

    def forget(self, address, block=True):
        """With block they stay out, although they still have the code, until we add them again."""
        if self.known.pop(address, None) is not None:
            self.codes.pop(address, None)
            if block:
                self.removed.add(address)
            self._save()

    def new_code(self):
        """For when the code got into the wrong hands. Friends in the list are not affected."""
        self.secret = secrets.token_bytes(SECRET)
        self._save()
