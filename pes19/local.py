"""What the game needs on the player's own PC: the pages behind CMD_GET_URLLIST.

Some pages answer the game itself, with a packed map like the servers do:
AUTH_STEAM comes before the login. This server does not use Steam: the host lets
friends in by name, so the page only says to go on. FLOW lists Live Updates;
there are none. The game gives up on going online if this page is missing.
The other pages are linked from the game's one-time terms screen and say whose
server this is.
"""
import asyncio
import logging
from urllib.parse import parse_qs

from . import mpack

log = logging.getLogger("pes19")
PAGES_PORT = 10080
NOTICE = ("PES 2019 Friends\n\nThis is a private server run by your friends. It is not run by Konami.\n"
          "Every match is played with the stock players.\n")
PAGES = ("EULA_PES", "EULA_PRIVACY_POLICY", "EULA_PRIVACY_NOTICE", "EULA_CHANGE_LOG", "EULA_MYCLUB",
         "EULA_STORE", "AUTH_STEAM", "FLOW")
ANSWERS = {
    "AUTH_STEAM": {"msgid": "CMD_AUTH_STEAM"},
    "FLOW": {"msgid": "CMD_GET_DLC_FILELIST", "dlcfile_list_count": 0, "dlcfile_list": [],
                 "variation_file_list_count": 0, "variation_file_list": []},
}
MAX_BODY = 1 << 16


def page(path, form=b""):
    """(content type, body) or None. The game writes two slashes before the name."""
    name, _, query = path.partition("?")
    name = name.strip("/")
    if name in ANSWERS:
        asked = parse_qs(form.decode("latin-1") or query)
        rqid = asked.get("rqid", ["0"])[0]
        rqid = int(rqid) if rqid.isascii() and rqid.isdigit() and len(rqid) < 10 else 0
        return "application/octet-stream", mpack.pack({"rqid": rqid, "result": "NOERR", **ANSWERS[name]})
    if name in PAGES:
        return "text/plain; charset=utf-8", NOTICE.encode()
    return None


async def _serve(reader, writer):
    try:
        head = (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)).decode("latin-1").split("\r\n")
        method, path = head[0].split(" ")[:2]
        size = next((int(line.split(":")[1]) for line in head[1:] if line.lower().startswith("content-length:")), 0)
        if not 0 <= size <= MAX_BODY:
            return
        form = await asyncio.wait_for(reader.readexactly(size), 10)     # not kept: it names the player's account
        found = page(path, form)
        log.info("page %s -> %s", path.split("?")[0], "ok" if found else "not found")
        kind, body = found or ("text/plain", b"")
        writer.write(f"HTTP/1.0 {'200 OK' if found else '404 Not Found'}\r\nContent-Type: {kind}\r\n"
                     f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode())
        writer.write(b"" if method == "HEAD" else body)
        await writer.drain()
    except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError, ValueError):
        pass
    finally:
        writer.close()


async def start_pages(port=PAGES_PORT):
    return await asyncio.start_server(_serve, "127.0.0.1", port)
