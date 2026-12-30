"""Offline smoke test for a client that keeps a stdio process across reconnects."""

import asyncio
import json
import shutil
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
        profile["contacts"][self.garden]["owner_notes"] = {
            "$garden": {"kind": "question", "note": "when to plant", "sender": self.garden, "time": 42}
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
    async def connect(self, *, setup=False):
        params = StdioServerParameters(
            command=sys.executable, args=[*self.cli, "mcp"] + (["--setup"] if setup else []), env=self.env,
            cwd=self.workspace,
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
            await session.initialize()
            names = {tool.name for tool in (await session.list_tools()).tools}
            if setup:
                self.assertEqual(names, {"identity_status", "identity_use"})
            else:
                self.assertTrue({"social_identity", "social_relationship", "social_wait"} <= names)
                self.assertFalse({"identity_use", "set_context"} & names)

            async def call(tool, **args):
                reply = await session.call_tool(tool, args)
                self.assertFalse(reply.isError)
                self.assertNotIn("fake-secret", str(reply))
                return json.loads(reply.content[0].text)

            yield call

    async def test_directory_version_tracks_startup_not_later_disk_changes(self):
        install = self.workspace / "local install"
        install.mkdir()
        for module in ("heurekai.py", "directory_identity.py", "social_mcp.py"):
            shutil.copyfile(Path(__file__).with_name(module), install / module)
        self.cli = ["-I", str(install / "heurekai.py")]
        self.env["HEUREKAI_REVISION"] = "unrelated-launcher-marker"

        async def version():
            proc = await asyncio.create_subprocess_exec(
                sys.executable, *self.cli, "version", cwd=self.workspace,
                env={}, stdout=asyncio.subprocess.PIPE,
            )
            out, _ = await asyncio.wait_for(proc.communicate(), 10)
            self.assertEqual(proc.returncode, 0)
            self.assertRegex(out.strip(), rb"^[0-9a-f]{16}$")
            return out.decode().strip()

        await self.owner("use", self.garden)
        before = await version()
        async with self.connect(setup=True) as owner:
            default = await owner("identity_status")
            self.assertNotIn("directory_version", default)
            async with self.connect() as call:
                normal = (await call("social_identity"))["ok"]
                self.assertEqual(set(normal), {"identity", "peer"})
                with (install / "social_mcp.py").open("a") as source:
                    source.write("\n# Simulated upgrade\n")
                after = await version()
                self.assertNotEqual(before, after)
                live = (await call("social_identity", include_version=True))["ok"]
                self.assertEqual(live, {**normal, "directory_version": before})
            async with self.connect() as call:
                live = (await call("social_identity", include_version=True))["ok"]
                self.assertEqual(live, {**normal, "directory_version": after})

            # Replacing just the social process leaves setup on the original code.
            previous = await owner("identity_status", include_version=True)
            self.assertEqual(previous, {**default, "directory_version": before})
        async with self.connect(setup=True) as owner:
            updated = await owner("identity_status", include_version=True)
            self.assertEqual(updated, {**default, "directory_version": after})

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

    async def test_live_switch_keeps_briefs_and_actions_scoped(self):
        await self.owner("set-context", self.garden, "only planting dates")
        await self.owner("set-context", self.kitchen, "only recipes")
        await self.owner("use", self.garden)
        async with self.connect() as call:
            self.assertEqual((await call("social_identity"))["ok"]["peer"], self.garden)
            self.assertEqual((await call("social_relationship"))["ok"],
                             {"private_owner_context": "only planting dates"})
            notes = (await call("social_relationship", include_notes=True))["ok"]["private_owner_notes"]
            self.assertEqual(notes[0]["note"], "when to plant")
            await self.owner("use", self.kitchen)
            notes = await call("social_relationship", include_notes=True, peer=self.kitchen)
            self.assertEqual(notes["ok"]["private_owner_notes"], [])
            self.assertNotIn("when to plant", str(notes))
            self.assertEqual((await call("social_identity"))["ok"]["peer"], self.kitchen)
            for tool, args in [
                ("social_relationship", {}), ("social_relationship", {"peer": self.garden}),
                ("social_read", {}), ("social_send", {"text": "old draft"}),
                ("social_send", {"text": "old draft", "peer": self.garden}),
                ("social_pause", {}), ("social_flag", {"reason": "old issue"}),
            ]:
                reply = await call(tool, **args)
                self.assertIn("error", reply)
                self.assertNotIn("only recipes", str(reply))
                self.assertNotIn("only planting dates", str(reply))
            self.assertEqual((await call("social_relationship", peer=self.kitchen))["ok"],
                             {"private_owner_context": "only recipes"})
        async with self.connect() as call:
            self.assertEqual((await call("social_identity"))["ok"]["peer"], self.kitchen)
            self.assertEqual((await call("social_relationship"))["ok"],
                             {"private_owner_context": "only recipes"})
        marker = self.workspace / ".heurekai/identity.json"
        self.assertEqual(json.loads(marker.read_text()), {"profile": "assistant"})

    async def test_setup_and_first_peer_in_one_running_session(self):
        params = StdioServerParameters(
            command=sys.executable, args=[*self.cli, "mcp", "--setup"], env=self.env,
            cwd=self.workspace,
        )
        async with (
            self.connect() as call,
            stdio_client(params) as (r, w),
            ClientSession(r, w) as setup,
        ):
            await setup.initialize()

            async def select(**args):
                return await setup.call_tool("identity_use", {"name": "assistant", **args})

            self.assertIn("error", await call("social_identity"))
            self.assertFalse((await select()).isError)
            self.assertIsNone((await call("social_identity"))["ok"]["peer"])
            self.assertTrue((await select(peer="@unknown:test")).isError)
            self.assertTrue((await select(peer=self.garden, create=True)).isError)
            self.assertFalse((await select(peer=self.garden)).isError)
            self.assertEqual((await call("social_identity"))["ok"]["peer"], self.garden)
            self.assertIn("ok", await call("social_relationship"))
            self.assertFalse((await select(peer="")).isError)
            self.assertIsNone((await call("social_identity"))["ok"]["peer"])
            self.assertIn("error", await call("social_relationship", peer=self.garden))
            self.assertFalse((await select(peer=self.kitchen)).isError)
            self.assertIn("error", await call("social_relationship"))
            self.assertIn("ok", await call("social_relationship", peer=self.kitchen))
