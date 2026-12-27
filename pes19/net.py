"""The friend network: message channels between PCs on any network, by public key.

Uses iroh. Both PCs call out, so no router needs a forwarded port and no address
has to be known. Relays run by iroh's makers introduce the two and pass encrypted
data on when a direct connection is impossible; they cannot read it.
"""
import asyncio
import base64
import logging

from . import mpack

log = logging.getLogger("pes19")
ALPN = b"pes19-friends/1"
MAX_MESSAGE = 1 << 18
MAX_QUEUE = 500                   # messages waiting for a friend who is not reading


def reason(error):
    """iroh keeps the text of its errors to itself."""
    return f"{type(error).__name__} {error.message() if callable(getattr(error, 'message', None)) else error}"[:300]


class Channel:
    """One open line to a friend: whole messages, in order, both ways."""

    def __init__(self, peer, stream, connection):
        self.peer = peer          # the other PC's address, proven by iroh
        self._send, self._receive, self._connection = stream.send(), stream.recv(), connection
        self._queue = asyncio.Queue(MAX_QUEUE)
        self.closed = False
        self.on_packet = lambda packet: None
        self._writer = asyncio.create_task(self._write())
        self._reader = asyncio.create_task(self._packets())

    def send(self, message):
        if self.closed:
            return
        try:
            self._queue.put_nowait(mpack.pack(message))
        except asyncio.QueueFull:
            log.warning("a friend's PC stopped reading; line closed")
            self.close()

    def send_packet(self, packet):
        """A small packet that may get lost, as fast as possible: match data."""
        try:
            if len(packet) <= (self._connection.max_datagram_size() or 0):
                self._connection.send_datagram(packet)
            else:
                self.send({"msgid": "PACKET", "data": base64.b64encode(packet).decode()})        # too long for one: with the messages then
        except Exception as error:
            log.debug("packet: %s", error)

    async def _packets(self):
        try:
            while True:
                self.on_packet(await self._connection.read_datagram())
        except Exception as error:                                    # the line closed
            log.debug("packets: %s", error)

    async def _write(self):
        try:
            while (data := await self._queue.get()) is not None:
                await self._send.write_all(len(data).to_bytes(4, "big") + data)
            await self._send.finish()
            await asyncio.wait_for(self._connection.closed(), 2)      # let the last message arrive
        except Exception as error:                                    # iroh raises its own classes
            log.debug("line: %s", error)
        finally:
            self.closed = True
            try:
                self._connection.close(0, b"bye")
            except Exception as error:
                log.debug("line: %s", error)

    async def receive(self):
        """The next message, or None once the line is closed."""
        try:
            size = int.from_bytes(await self._receive.read_exact(4), "big")
            if size > MAX_MESSAGE:
                raise ValueError("message too long")
            message = mpack.unpack(await self._receive.read_exact(size))
            if not isinstance(message, dict):
                raise ValueError("not a message")
            if message.get("msgid") != "PACKET":
                return message
            self.on_packet(base64.b64decode(message["data"]))
            return await self.receive()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            log.debug("line: %s", error)
            self.close()
            return None

    def close(self):
        """Send what is queued, then hang up."""
        if not self.closed:
            self.closed = True
            try:
                self._queue.put_nowait(None)
            except asyncio.QueueFull:
                self._writer.cancel()


class Node:
    def __init__(self, key, on_channel):
        self.key, self.on_channel = key, on_channel
        self.address, self._endpoint, self._tasks = b"", None, set()

    async def start(self):
        import iroh               # large; only the PC that plays needs it
        iroh.iroh_ffi.uniffi_set_default_event_loop(asyncio.get_running_loop())
        self._iroh = iroh
        self._endpoint = await iroh.Endpoint.bind(iroh.EndpointOptions(alpns=[ALPN], secret_key=self.key))
        self.address = self._endpoint.id().to_bytes()
        self._run(self._accept())
        return self

    def _run(self, work):
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _accept(self):
        while (incoming := await self._endpoint.accept_next()) is not None:
            self._run(self._welcome(incoming))

    async def _welcome(self, incoming):
        try:
            async with asyncio.timeout(15):
                connection = await (await incoming.accept()).connect()
                stream = await connection.accept_bi()
        except Exception as error:
            log.debug("a PC called but the line failed: %s", reason(error))
            return
        await self.on_channel(Channel(connection.remote_id().to_bytes(), stream, connection))

    async def dial(self, address, timeout=15):
        """A channel to that PC, or ConnectionError. The caller has to send first."""
        iroh = self._iroh
        try:
            async with asyncio.timeout(timeout):
                await self._endpoint.online()
                target = iroh.EndpointAddr(iroh.EndpointId.from_bytes(address), None, [])
                connection = await self._endpoint.connect(target, ALPN)
                return Channel(address, await connection.open_bi(), connection)
        except Exception as error:
            raise ConnectionError(f"friend not reachable: {reason(error)}") from error

    async def stop(self):
        for task in list(self._tasks):
            task.cancel()
        if self._endpoint:
            await self._endpoint.close()
