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

    async def test_legacy_token_and_low_balance(self):
        old = json.dumps([h.DOMAIN, "private-grant"]).encode()
        h.grant_path().write_bytes(Fernet(h.KEY.read_bytes()).encrypt(old))
        self.assertIsNone(h.token_status()["estimated_remaining"])
        with patch("builtins.print") as output:
            await h.main(["token-balance", "5"])
            await h.provision("one", saved=True)
            self.assertNotIn("running low", str(output.call_args_list))
            await h.provision("two", saved=True)
            self.assertEqual(h.token_status()["estimated_remaining"], 3)
            self.assertIn("running low", str(output.call_args_list))
            await h.main(["token-status"])
            await h.main(["token-request"])
            self.assertIn("privately issue", str(output.call_args_list))
            self.assertNotIn("private-grant", str(output.call_args_list))
            self.assertEqual(self.used, 2)
            with self.assertRaises(ValueError):
                await h.main(["token-balance", "-2"])
            self.assertEqual(h.grant(), "private-grant")
            self.assertNotIn(b"private-grant", h.grant_path().read_bytes())

    async def test_balance_provenance_and_correction(self):
        old = json.dumps([h.DOMAIN, "private-grant", 8]).encode()
        h.grant_path().write_bytes(Fernet(h.KEY.read_bytes()).encrypt(old))
        with patch("builtins.print"):
            await h.provision("first", saved=True)
            self.assertEqual(h.token_status()["estimated_remaining"], 7)
            self.assertNotIn("estimate_basis", h.token_status())
            await h.main(["token-balance", "5"])
            initial = h.token_status()["estimate_basis"]
            self.assertEqual(initial["entered_balance"], 5)
            self.assertTrue(initial["entered_at"].endswith("Z"))
            await h.provision("second", saved=True)
            await h.provision("third", saved=True)
            self.assertEqual(h.token_status()["estimate_basis"],
                             {**initial, "local_registrations": 2})
            self.assertEqual(h.token_status()["estimated_remaining"], 3)
            await h.main(["token-balance", "2"])
            corrected = h.token_status()["estimate_basis"]
            self.assertEqual(corrected["entered_balance"], 2)
            self.assertEqual(corrected["local_registrations"], 0)
            h.set_grant("replacement")
            self.assertNotIn("estimate_basis", h.token_status())

    async def test_request_quantity_is_local_and_never_uses_saved_token(self):
        with patch("builtins.print") as output, patch.object(h, "grant_info", side_effect=AssertionError):
            await h.main(["token-request"])
            self.assertIn("one registration", output.call_args.args[0])
            await h.main(["token-request", "12"])
            self.assertIn("12 registrations", output.call_args.args[0])
            self.assertIn(h.DOMAIN, output.call_args.args[0])
            self.assertNotIn("private-grant", str(output.call_args_list))
            for invalid in (["0"], ["-1"], ["2", "3"], ["many"]):
                with self.assertRaises(ValueError):
                    await h.main(["token-request", *invalid])
        self.assertEqual(self.used, 0)

    async def test_rejected_and_uncertain_allowance(self):
        h.set_grant("revoked", 5)
        with self.assertRaisesRegex(ValueError, "token-request"):
            await h.provision("rejected", saved=True)
        self.assertEqual(h.token_status()["estimated_remaining"], 5)
        h.set_grant("private-grant", 1)
        with patch("builtins.print"):
            await h.provision("final", saved=True)
        self.assertEqual(h.token_status()["estimated_remaining"], 0)
        self.assertIn("request", h.token_status())
        self.mode = "uncertain"
        with self.assertRaisesRegex(ValueError, "incomplete"):
            await h.provision("uncertain", saved=True)
        self.assertIsNone(h.token_status()["estimated_remaining"])
        await h.main(["token-forget"])
        self.assertFalse(h.token_status()["configured"])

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
