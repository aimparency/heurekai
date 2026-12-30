import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from aiohttp import web
from aiohttp.test_utils import TestServer
from cryptography.fernet import Fernet

import heurekai as h


class Registration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.used = 0
        self.mode = "normal"
        app = web.Application()
        app.router.add_post("/_matrix/client/v3/register", self.register)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        for context in (
            patch.dict(os.environ, HOME=tmp.name),
            patch.multiple(
                h,
                ROOT=self.root / "data",
                KEY=self.root / "key",
                DOMAIN="example.org",
                SERVER=str(server.make_url("/")).rstrip("/"),
            ),
        ):
            context.start()
            self.addCleanup(context.stop)
        h.KEY.write_bytes(Fernet.generate_key())
        h.set_grant("private-grant")
        (self.root / ".bowman").mkdir()
        (self.root / ".bowman" / "meta.json").write_text('{"repoId":"id"}')

    async def register(self, request):
        body = await request.json()
        if "auth" not in body:
            return web.json_response(
                {
                    "flows": [{"stages": ["m.login.registration_token"]}],
                    "session": "test",
                },
                status=401,
            )
        if self.mode == "uncertain":
            return web.json_response({}, status=500)
        if self.used >= 20 or body["auth"]["token"] != "private-grant":
            return web.json_response({}, status=401)
        self.used += 1
        return web.json_response(
            {
                "user_id": "@" + body["username"] + ":example.org",
                "access_token": "device-token",
                "device_id": "test",
            }
        )

    async def test_standalone_profile(self):
        with (
            patch.object(h, "client") as client,
            patch.object(h, "sync", new_callable=AsyncMock) as sync,
            patch.object(h, "space_ref", side_effect=AssertionError),
        ):
            client.return_value.__aenter__.return_value = (object(), {})
            await h.main(["register-profile", "assistant"])
            sync.assert_awaited_once()
        data = h.load("assistant")
        self.assertNotIn("binding", data)
        self.assertEqual(data["user"], "@heurekai-assistant:example.org")
        self.assertEqual(self.used, 1)

    async def test_server_limit(self):
        self.assertNotIn(b"private-grant", h.grant_path().read_bytes())
        for n in range(20):
            await h.provision("test" + str(n), h.grant())
        with self.assertRaisesRegex(ValueError, "rejected"):
            await h.provision("another", h.grant())
        self.assertFalse(h.directory("another").exists())
        await h.main(["token-forget"])
        self.assertEqual(h.load("test0")["token"], "device-token")
        with self.assertRaises(ValueError):
            h.grant()

    async def test_scope_and_retry(self):
        with patch.object(h, "DOMAIN", "elsewhere.example"):
            with self.assertRaises(ValueError):
                h.grant()
        h.set_grant("revoked")
        with self.assertRaisesRegex(ValueError, "rejected"):
            await h.provision("garden", h.grant())
        h.set_grant("private-grant")
        await h.provision("garden", h.grant(), h.space_ref(self.root))
        with self.assertRaisesRegex(ValueError, "Already linked"):
            await h.provision("second", h.grant(), h.space_ref(self.root))
        self.assertEqual(self.used, 1)

    async def test_uncertain(self):
        self.mode = "uncertain"
        with self.assertRaises(ValueError):
            await h.provision("maybe", h.grant())
        with self.assertRaisesRegex(ValueError, "pending"):
            await h.provision("maybe", h.grant())

    async def test_owner_socket(self):
        sock = self.root / ".config/heurekai/register.sock"

        async def send(**data):
            r, w = await asyncio.open_unix_connection(sock)
            w.write(json.dumps(data).encode() + b"\n")
            response = json.loads(await r.readline())
            w.close()
            return response

        async def fake_bootstrap(name, path):
            await h.provision(name, h.grant(), h.space_ref(path))

        with patch.object(h, "register_space", fake_bootstrap):
            task = asyncio.create_task(h.allow_registration(self.root))
            for _ in range(100):
                if sock.exists():
                    break
                await asyncio.sleep(0.01)
            self.assertIn("error", await send(path="/other", op="register"))
            self.assertEqual(
                await send(path=str(self.root.resolve()), op="status"),
                {"domain": "example.org"},
            )
            result = await send(
                path=str(self.root.resolve()),
                op="register",
                domain="example.org",
                name="garden",
            )
            self.assertEqual(result["identity"], "@heurekai-garden:example.org")
            await asyncio.wait_for(task, 2)
            self.assertFalse(sock.exists())
