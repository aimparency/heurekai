import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

import heurekai as h


class ContactLink(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.enterContext(
            patch.multiple(h, ROOT=home / "state", KEY=home / "key", DOMAIN="")
        )
        h.initialize_key()
        h.save(
            "private-name",
            {
                "user": "@garden:example.org",
                "device": "private-device",
                "token": "private-token",
                "contacts": {
                    "friend": {"context": "private note", "room": "!private:test"}
                },
            },
        )

    async def output(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            await h.main(["identity", "private-name", *args])
        return buf.getvalue().strip()

    async def test_link_is_offline_and_existing_json_stays_compatible(self):
        profile = h.directory("private-name") / "profile"
        before = profile.read_bytes()
        with patch.object(h.aiohttp, "ClientSession") as network:
            self.assertEqual(
                await self.output("--link"), "https://matrix.to/#/@garden:example.org"
            )
            self.assertEqual(json.loads(await self.output()), "@garden:example.org")
            network.assert_not_called()
        self.assertEqual(profile.read_bytes(), before)

    async def test_reserved_characters_stay_in_one_fragment_component(self):
        user = "@a/b+c=1:example.org:8448"
        h.save("private-name", {"user": user, "device": "d", "token": "t"})
        link = urlsplit(await self.output("--link"))
        self.assertEqual(link.netloc, "matrix.to")
        self.assertEqual(link.fragment, "/@a%2Fb%2Bc%3D1:example.org:8448")
        self.assertEqual(unquote(link.fragment[1:]), user)

    async def test_pending_registration_and_unrecognized_options_fail(self):
        h.save("private-name", {"user": "@garden:example.org"})
        with self.assertRaisesRegex(ValueError, "Registration incomplete"):
            await self.output("--link")
        with self.assertRaisesRegex(ValueError, "Usage"):
            await self.output("--publish")
