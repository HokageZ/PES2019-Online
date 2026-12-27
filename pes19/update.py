"""New versions: found on the project's page, loaded beside the game, installed once it is closed.

Each release has a small file, update.json, with its version and the size and SHA-256 of the
setup program. Nothing is sent but the request for these files. What was loaded is used only
if it is exactly what update.json describes, and only if it is newer than this version.
"""
import hashlib
import http.client
import json
import logging
import os
import re
import shutil
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

import certifi

from . import VERSION, windows

log = logging.getLogger("pes19")
PAGE = os.environ.get("PES19_UPDATE_PAGE") or "https://github.com/HokageZ/pes2019-online/releases/"     # the variable is for tests
DETAILS, PROGRAM = "update.json", "PES19-Online-Setup.exe"
MAX_SIZE = 300 << 20
FIRST, AGAIN = 10, 3600           # seconds until the first look, and between two
ERRORS = OSError, ValueError, http.client.HTTPException


def numbers(version):
    """"0.4.0" -> (0, 4, 0)"""
    if not isinstance(version, str) or not re.fullmatch(r"\d{1,4}(\.\d{1,4}){2}", version, re.ASCII):
        raise ValueError(f"not a version: {str(version)[:20]!r}")
    return tuple(map(int, version.split(".")))


@dataclass(frozen=True)
class Release:
    version: str
    size: int
    sha256: str

    def newer(self, than=VERSION):
        return numbers(self.version) > numbers(than)


def describe(program, version=VERSION):
    """The text of update.json for a finished setup program."""
    with open(program, "rb") as f:
        return json.dumps({"version": version, "size": os.path.getsize(program), "sha256": hashlib.file_digest(f, "sha256").hexdigest()})


class _StayEncrypted(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, url):
        if not url.startswith("https://"):
            raise urllib.error.URLError("sent to a page without encryption")
        return super().redirect_request(request, response, code, message, headers, url)


def _open(address):
    # The certificates Windows has, for PCs whose virus scanner adds its own, and the usual ones, which
    # Windows only fetches when one of its own programs asks for them.
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), _StayEncrypted)
    return opener.open(urllib.request.Request(address, headers={"User-Agent": "PES19-Online"}), timeout=15)


def latest():
    """The newest release."""
    with _open(f"{PAGE}latest/download/{DETAILS}") as answer:
        said = json.loads(answer.read(10000))
    if not isinstance(said, dict):
        raise ValueError("update.json: not a description")
    release = Release(said.get("version"), said.get("size"), said.get("sha256"))
    numbers(release.version)
    if type(release.size) is not int or not 0 < release.size <= MAX_SIZE or \
            not isinstance(release.sha256, str) or not re.fullmatch("[0-9a-f]{64}", release.sha256):
        raise ValueError("update.json: wrong size or checksum")
    return release


class Updater:
    """Looks for a newer version and loads it into `folder`, with start() in a thread of its own."""

    def __init__(self, folder):
        self.folder, self.path = folder, os.path.join(folder, PROGRAM)
        self.release, self.ready, self.loading, self.share = None, False, False, 0.0
        self.paused = False                    # during a match: loading would make it lag
        self._stopped, self._wake = False, threading.Event()

    def start(self, after=FIRST):
        threading.Thread(target=self._run, args=(after,), daemon=True).start()

    def _run(self, after):
        while True:
            self._wake.wait(after)
            self._wake.clear()
            if self._stopped:
                return
            try:
                self.load()
            except ERRORS as error:            # no internet, for example: next time
                log.info("updates: %s", error)
            after = AGAIN

    def look(self):
        """Look now, not in an hour."""
        self._wake.set()

    def stop(self):
        self._stopped = True
        self._wake.set()

    def load(self):
        """True once a newer version is here, whole and unchanged."""
        self.loading = True
        try:
            release = latest()
            if not release.newer():
                self.ready = False
                shutil.rmtree(self.folder, ignore_errors=True)       # what the last update left
                return False
            if not (self.ready and self.release == release):
                self.release, self.ready, self.share = release, False, 0.0
                if not self.whole():
                    self._download()
                self.ready = True
                log.info("version %s is ready", release.version)
            return True
        finally:
            self.loading = False

    def whole(self):
        """Is the file here the one that was described?"""
        try:
            with open(self.path, "rb") as f:
                return os.path.getsize(self.path) == self.release.size and hashlib.file_digest(f, "sha256").hexdigest() == self.release.sha256
        except OSError:
            return False

    def _download(self):
        os.makedirs(self.folder, exist_ok=True)
        part, digest, got = self.path + ".part", hashlib.sha256(), 0
        log.info("loading version %s", self.release.version)
        with _open(f"{PAGE}download/v{self.release.version}/{PROGRAM}") as source, open(part, "wb") as target:
            while got <= self.release.size and (piece := source.read(1 << 16)):
                target.write(piece)
                digest.update(piece)
                got += len(piece)
                self.share = min(1.0, got / self.release.size)
                while self.paused and not self._stopped:
                    time.sleep(0.2)
                if self._stopped:
                    raise OSError("stopped while loading")
        if (got, digest.hexdigest()) != (self.release.size, self.release.sha256):
            os.remove(part)
            raise ValueError("what was loaded is not what the release describes")
        os.replace(part, self.path)

    def install(self, game):
        """Let the new version put itself in place. This one has to end meanwhile."""
        if not (self.ready and self.whole()):
            return False
        subprocess.Popen([self.path, "--update", game], env=windows._clean_start(), creationflags=windows.NO_WINDOW,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
