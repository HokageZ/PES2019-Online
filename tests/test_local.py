"""The opening steps, as the real game was seen taking them."""
import asyncio
import struct
import unittest

from pes19 import local, mpack
from pes19.stun import Stun

from .helpers import ServerCase, schema_problems


class OpeningSteps(ServerCase):
    async def test_everything_the_game_asks_before_login_is_answered(self):
        gate = await self.client("gate")
        for name in ("CMD_GET_SVRLIST", "CMD_GET_URLLIST", "CMD_GET_SVRVERSION", "CMD_GET_SVRTIME",
                     "CMD_GET_EULA_NATION_CODE", "CMD_GET_EULA_NATION_LIST", "CMD_GET_GLOBALINFOTITLELIST"):
            reply = await gate.ask(name, patch_version="1.02.00", dlc_version="2.00", livedata_version="0")
            self.assertEqual(reply["result"], "NOERR", name)
            self.assertEqual(schema_problems(reply, "response"), [])

    async def test_version_echoes_the_game(self):
        gate = await self.client("gate")
        reply = await gate.ask("CMD_GET_SVRVERSION", patch_version="9.9", dlc_version="8.8", livedata_version="7")
        self.assertEqual([reply[k] for k in ("version", "patch_version", "dlc_version", "livedata_version")],
                         ["9.9", "9.9", "8.8", "7"])

    async def test_player_list_is_a_single_player(self):
        # A list here crashed the real game right after its first login.
        ana = await self.player("ana")
        reply = await ana.menu.ask("CMD_GET_PLAYERLIST")
        self.assertIsInstance(reply["player_data"], dict)
        self.assertEqual(reply["player_data"]["pname"], {"name": "ana"})

    async def test_device_ids_are_not_logged(self):
        client = await self.client("account")
        await client.ask("CMD_SEND_PSID", psid_high=0, psid_low=123456789, xb1_device_id="")
        self.assertNotIn("123456789", self.log_text())


class Pages(unittest.IsolatedAsyncioTestCase):
    async def fetch(self, request):
        server = await local.start_pages(0)
        self.addCleanup(server.close)
        reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
        writer.write(request)
        data = await asyncio.wait_for(reader.read(), 5)
        writer.close()
        head, _, body = data.partition(b"\r\n\r\n")
        return head.split(b"\r\n")[0], body

    async def test_login_page_as_the_game_posts_it(self):
        status, body = await self.fetch(b"POST //AUTH_STEAM HTTP/1.0\r\nContent-Length: 3\r\n\r\na=b")
        self.assertIn(b"200", status)
        self.assertEqual(mpack.unpack(body), {"msgid": "CMD_AUTH_STEAM", "rqid": 0, "result": "NOERR"})

    async def test_live_update_list_is_empty(self):
        status, body = await self.fetch(b"GET /FLOW?msgid=x&rqid=62&file_type=FLOW HTTP/1.0\r\n\r\n")
        self.assertIn(b"200", status)
        reply = mpack.unpack(body)
        self.assertEqual((reply["rqid"], reply["dlcfile_list"], reply["variation_file_list"]), (62, [], []))
        for rqid in (b"-1", b"x", b"9" * 40, b"\xb2"):
            body = (await self.fetch(b"GET /FLOW?rqid=" + rqid + b" HTTP/1.0\r\n\r\n"))[1]
            self.assertEqual(mpack.unpack(body)["rqid"], 0, rqid)

    async def test_notice_and_unknown_page(self):
        self.assertIn(b"not run by Konami", (await self.fetch(b"GET /EULA_PES?lang=AR HTTP/1.0\r\n\r\n"))[1])
        self.assertIn(b"404", (await self.fetch(b"GET /../secret HTTP/1.0\r\n\r\n"))[0])

    async def test_rubbish_is_dropped(self):
        self.assertEqual(await self.fetch(b"nonsense\r\n\r\n"), (b"", b""))
        self.assertEqual(await self.fetch(b"POST / HTTP/1.0\r\nContent-Length: 99999999\r\n\r\n"), (b"", b""))


class ConnectionTest(unittest.IsolatedAsyncioTestCase):
    async def test_answers_come_from_where_the_game_asked(self):
        stun = Stun(ports=(0, 0), report="192.168.1.2")
        await stun.start()
        self.addCleanup(stun.stop)
        for change, sender in ((None, 0), (2, 1), (4, 2), (6, 3)):
            got = asyncio.get_running_loop().create_future()

            class Asker(asyncio.DatagramProtocol):
                def datagram_received(self, data, address, got=got):
                    got.set_result((data, address))
            transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(Asker, ("127.0.0.1", 0))
            body = b"" if change is None else struct.pack(">HHI", 3, 4, change)
            asked = struct.pack(">HHI", 1, len(body), 0x2112A442) + bytes(12) + body
            transport.sendto(asked, stun.places[0])
            data, address = await asyncio.wait_for(got, 3)
            self.assertEqual(address, stun.places[sender])
            self.assertEqual(data[:2] + data[4:20], b"\x01\x01" + asked[4:20])
            # first attribute: the address the game believes it has, with its real port
            self.assertEqual(data[20:32], struct.pack(">HHBBH4B", 1, 8, 0, 1, transport.get_extra_info("sockname")[1],
                                                      192, 168, 1, 2))
            transport.close()

    async def test_rubbish_is_ignored(self):
        from pes19.stun import read
        for data in (b"", b"x" * 19, bytes(20), b"\0\1\0\4" + bytes(16), b"\0\1\0\4" + bytes(16) + b"\0\3\xff\xff"):
            self.assertIsNone(read(data))


if __name__ == "__main__":
    unittest.main()
