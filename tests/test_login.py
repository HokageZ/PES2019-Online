"""Simulated clients walking through login over real sockets."""
import base64
import os
import unittest

from pes19 import ncl
from pes19.stock import StockRule
from tests.helpers import APPROVED, CHALLENGE, EDITED, STOCK, ServerCase, digest


class Login(ServerCase):
    async def test_full_login_both_encodings(self):
        for name, encrypted in (("ana", True), ("ben", False)):
            player = await self.player(name, encrypted=encrypted)
            self.assertEqual(player.result, "NOERR")
            self.assertGreater(player.pid, 0)
            self.assertEqual(player.menu.unexpected, [])

    async def test_edited_players_may_come_in(self):
        ana, ben = await self.player("ana", player_sum=EDITED), await self.player("ben", entry_sum=EDITED)
        self.assertEqual((ana.result, ben.result), ("NOERR", "NOERR"))
        self.assertEqual((await ana.menu.ask("CMD_GET_LOBBYLIST"))["result"], "NOERR")
        cem = await self.player("cem")
        self.assertEqual(cem.result, "NOERR")
        self.assertEqual((self.server.online(), self.server.edited()), (["ana", "ben", "cem"], ["ana", "ben"]))

    async def test_malformed_hashes_never_count_as_stock(self):
        client = await self.client()
        for bad in (None, "", "!!", 5, b"", ["x"], {"a": 1}, "AAAA", digest(STOCK["player_sum"]).hex()):
            reply = await client.ask("CMD_LOGIN", username="ana", parabin={"player_hash": bad, "entry_hash": bad})
            self.assertEqual(reply["result"], "NOERR", bad)
            self.assertFalse(any(self.server._is_stock(s) for s in self.server._sessions), bad)
            reply = await client.ask("CMD_CHECK_CHEAT", param_check_sum=bad, entry_check_sum=bad)
            self.assertEqual(reply["result"], "NOERR", bad)            # an error would lock the game out
            self.assertFalse(any(self.server._may_play(s) for s in self.server._sessions), bad)

    async def test_hash_with_line_break_is_accepted(self):
        fields = {name: base64.b64encode(digest(STOCK[key])).decode() + "\r\n"
                  for name, key in (("player_hash", "player_sum"), ("entry_hash", "entry_sum"))}
        reply = await (await self.client()).ask("CMD_LOGIN", username="ana", **fields)
        self.assertEqual(reply["result"], "NOERR")

    async def test_learned_fingerprint_then_works(self):
        """The fingerprint from a clean login also fits the sums that come later."""
        rule = StockRule(CHALLENGE, [StockRule.candidate(digest(STOCK["player_sum"]), digest(STOCK["entry_sum"]))])
        self.assertTrue(rule.sums_ok(STOCK["player_sum"], STOCK["entry_sum"]))
        self.assertFalse(rule.sums_ok(EDITED, STOCK["entry_sum"]))

    async def test_strangers_and_double_logins_are_refused(self):
        self.assertEqual((await self.player("stranger")).result, "ERR_NOTREGISTERED")
        self.assertEqual((await self.player("ana")).result, "NOERR")
        self.assertEqual((await self.player("ana")).result, "ERR_ALREADYLOGGEDIN")

    async def test_garbage_drops_only_that_client(self):
        bad = await self.client()
        bad._writer.write(os.urandom(4096))
        with self.assertRaises(ConnectionError):
            await bad.ask("CMD_GET_SVRTIME")
        self.assertEqual((await (await self.client()).ask("CMD_GET_SVRTIME"))["result"], "NOERR")

    async def test_unknown_command_is_answered(self):
        reply = await (await self.player("ana")).menu.ask("CMD_GET_RANKING")
        self.assertEqual(reply["result"], "ERR_SERVERNOTREADY")


if __name__ == "__main__":
    unittest.main()
