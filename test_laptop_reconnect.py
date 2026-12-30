"""Offline smoke test for a client that keeps a stdio process across reconnects."""

import asyncio
import json
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

from cryptography.fernet import Fernet
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class LaptopReconnect(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.workspace = home / "new checkout"
        self.workspace.mkdir()
        state = home / "state"
        key = home / "key"
        key.write_bytes(Fernet.generate_key())
        self.env = {
            "HOME": str(home),
            "HEUREKAI_HOME": str(state),
            "HEUREKAI_KEY": str(key),
            "HEUREKAI_DOMAIN": "example.org",
        }
        self.cli = ["-I", str(Path(__file__).resolve().with_name("heurekai.py"))]
        self.garden = "@garden:example.org"
        self.kitchen = "@kitchen:elsewhere.example"
        profile = {
            "user": "@assistant:example.org",
            "token": "fake-secret",
            "contacts": {
                peer: {"user": peer, "room": f"!{i}:example.org", "status": "connected"}
                for i, peer in enumerate([self.garden, self.kitchen])
            },
        }
        folder = state / "assistant"
        folder.mkdir(parents=True)
        (folder / "profile").write_bytes(
            Fernet(key.read_bytes()).encrypt(json.dumps(profile).encode())
        )

    async def owner(self, op, peer, note=""):
        proc = await asyncio.create_subprocess_exec(
            sys.executable, *self.cli, op, "assistant", peer,
            cwd=self.workspace, env=self.env, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(note.encode()), 10)
        self.assertEqual(proc.returncode, 0, err)
        self.assertNotIn(b"fake-secret", out + err)

    @asynccontextmanager
    async def connect(self):
        params = StdioServerParameters(
            command=sys.executable, args=[*self.cli, "mcp"], env=self.env,
            cwd=self.workspace,
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
            await session.initialize()
            names = {tool.name for tool in (await session.list_tools()).tools}
            self.assertTrue({"social_identity", "social_relationship", "social_wait"} <= names)
            self.assertFalse({"identity_use", "set_context"} & names)

            async def call(tool):
                reply = await session.call_tool(tool, {})
                self.assertFalse(reply.isError)
                self.assertNotIn("fake-secret", str(reply))
                return json.loads(reply.content[0].text)

            yield call

    async def test_stdio_outlives_socket_deadline_and_respects_unlink(self):
        await self.owner("use", self.garden)
        # Accelerate only the standalone gateway's 30-minute sleep in the child.
        self.cli = ["-I", "-c", """
import asyncio, runpy, sys
from pathlib import Path
original = asyncio.sleep
async def accelerated(delay, *args, **kwargs):
    return await original(0.1 if delay == 1800 else delay, *args, **kwargs)
asyncio.sleep = accelerated
sys.argv.pop(0)
sys.path.insert(0, str(Path(sys.argv[0]).parent))
runpy.run_path(sys.argv[0], run_name="__main__")
""", self.cli[-1]]
        async with self.connect() as call:
            await asyncio.sleep(0.3)
            self.assertEqual((await call("social_identity"))["ok"]["peer"], self.garden)
            proc = await asyncio.create_subprocess_exec(
                sys.executable, *self.cli, "unlink", env=self.env, cwd=self.workspace,
                stdout=asyncio.subprocess.DEVNULL,
            )
            self.assertEqual(await asyncio.wait_for(proc.wait(), 10), 0)
            for tool in ("social_identity", "social_relationship", "social_wait"):
                self.assertIn("error", await call(tool))

    async def test_old_session_loses_access_and_new_one_sees_only_selected_brief(self):
        await self.owner("set-context", self.garden, "only planting dates")
        await self.owner("set-context", self.kitchen, "only recipes")
        await self.owner("use", self.garden)
        async with self.connect() as call:
            self.assertEqual((await call("social_identity"))["ok"]["peer"], self.garden)
            self.assertEqual((await call("social_relationship"))["ok"],
                             {"private_owner_context": "only planting dates"})
            await self.owner("use", self.kitchen)
            for tool in ("social_identity", "social_relationship"):
                reply = await call(tool)
                self.assertIn("error", reply)
                self.assertNotIn("only recipes", str(reply))
                self.assertNotIn("only planting dates", str(reply))
        async with self.connect() as call:
            self.assertEqual((await call("social_identity"))["ok"]["peer"], self.kitchen)
            self.assertEqual((await call("social_relationship"))["ok"],
                             {"private_owner_context": "only recipes"})
        marker = self.workspace / ".heurekai/identity.json"
        self.assertEqual(json.loads(marker.read_text()), {"profile": "assistant"})
