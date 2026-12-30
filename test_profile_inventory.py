import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import heurekai as h


class Inventory(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.enterContext(
            patch.multiple(h, ROOT=home / "state", KEY=home / "key", DOMAIN="")
        )
        h.initialize_key()

    async def inventory(self):
        output = io.StringIO()
        with (
            redirect_stdout(output),
            patch.object(h.aiohttp, "ClientSession") as network,
        ):
            await h.main(["profiles"])
        network.assert_not_called()
        return json.loads(output.getvalue())

    async def test_unbound_offline_inventory_is_private_and_read_only(self):
        h.save(
            "garden",
            {
                "user": "@garden:example.org",
                "token": "sensitive",
                "device": "secret-device",
                "pickle": "private",
                "password": "password",
                "contacts": {"other": {"context": "note"}},
                "history": {"room": "message"},
            },
        )
        h.save("draft", {"user": "@draft:example.org"})
        h.directory("busy").mkdir()
        (h.directory("busy") / "pending").write_bytes(b"partial")
        (h.ROOT / ".directories").mkdir()
        before = {p: p.read_bytes() for p in h.ROOT.rglob("*") if p.is_file()}
        self.assertEqual(
            await self.inventory(),
            [
                {"name": "busy", "status": "pending-write"},
                {
                    "name": "draft",
                    "identity": "@draft:example.org",
                    "status": "incomplete",
                },
                {
                    "name": "garden",
                    "identity": "@garden:example.org",
                    "status": "stored",
                },
            ],
        )
        self.assertEqual(
            before, {p: p.read_bytes() for p in h.ROOT.rglob("*") if p.is_file()}
        )
        self.assertIn(
            "error", await h.social_gateway("garden", "other")({"op": "profiles"})
        )

    async def test_missing_empty_damaged_and_linked(self):
        with self.assertRaisesRegex(ValueError, "HEUREKAI_HOME"):
            await self.inventory()
        self.assertFalse(h.ROOT.exists())
        h.ROOT.mkdir()
        self.assertEqual(await self.inventory(), [])
        h.save("broken", {"user": "@broken:test"})
        (h.directory("broken") / "profile").write_bytes(b"corrupt")
        h.save("ok", {"user": "@ok:test"})
        (h.ROOT / "linked").symlink_to(h.directory("ok"))
        h.directory("alias").mkdir()
        (h.directory("alias") / "profile").symlink_to(h.directory("ok") / "profile")
        self.assertEqual(
            await self.inventory(),
            [
                {"name": "alias", "status": "unreadable"},
                {"name": "broken", "status": "unreadable"},
                {"name": "ok", "identity": "@ok:test", "status": "incomplete"},
            ],
        )
        h.KEY.unlink()
        self.assertTrue(
            all(r["status"] == "unreadable" for r in await self.inventory())
        )
