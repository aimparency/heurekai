import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import heurekai as h


class OwnerKey(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.enterContext(
            patch.multiple(
                h, ROOT=home / "state", KEY=home / "key", DOMAIN="example.org"
            )
        )

    async def test_init_is_exclusive_and_never_adopts_existing_state(self):
        await h.main(["init"])
        key = h.KEY.read_bytes()
        with self.assertRaisesRegex(ValueError, "Skip init"):
            await h.main(["init"])
        self.assertEqual(h.KEY.read_bytes(), key)
        for record in (
            "garden/profile",
            "garden/pending",
            ".registration-other.example",
        ):
            with (
                self.subTest(record=record),
                patch.object(h, "KEY", h.KEY.with_name("other")),
            ):
                path = h.ROOT / record
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
                with self.assertRaisesRegex(ValueError, "original key"):
                    await h.main(["init"])
                self.assertFalse(h.KEY.exists())
                path.unlink()

    async def test_restore_setting_without_replacing_grant_or_profile(self):
        await h.main(["init"])
        h.set_grant("private-grant", 4)
        h.save("garden", {"user": "@garden:example.org"})
        records = [h.grant_path(), h.directory("garden") / "profile"]
        original = [p.read_bytes() for p in records]
        with patch.object(h, "KEY", h.KEY.with_name("wrong")):
            for candidate in (None, b"invalid", h.Fernet.generate_key()):
                if candidate:
                    h.KEY.write_bytes(candidate)
                with self.assertRaisesRegex(ValueError, "HEUREKAI_KEY"):
                    h.load("garden")
                with (
                    patch("sys.stdin", io.StringIO("replacement-secret\n")),
                    self.assertRaisesRegex(ValueError, "HEUREKAI_KEY") as err,
                ):
                    await h.main(["token-set"])
                self.assertNotIn("secret", str(err.exception))
                self.assertEqual([p.read_bytes() for p in records], original)
        self.assertEqual(h.grant(), "private-grant")
        self.assertEqual(h.token_status()["estimated_remaining"], 4)
        self.assertEqual(h.load("garden")["user"], "@garden:example.org")
        h.set_grant("replacement", 8)
        self.assertEqual(h.grant(), "replacement")

    async def test_malformed_key_stops_before_registration(self):
        h.KEY.write_bytes(b"invalid")
        with patch.object(h.aiohttp, "ClientSession") as http:
            with self.assertRaisesRegex(ValueError, "invalid key"):
                await h.register("garden", "fixture", None)
            http.assert_not_called()
        self.assertFalse(h.directory("garden").exists())
