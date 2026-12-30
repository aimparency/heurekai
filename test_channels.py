import asyncio
import json
import sys
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path

import directory_identity as di


class Directory(unittest.TestCase):
    def test_owner_binding(self):
        def load(name):
            return {
                "user": "@me:test",
                "token": "fake",
                "contacts": {
                    "p": {
                        "user": "@peer:test",
                        "room": "!a:test",
                        "status": "connected",
                    }
                },
            }

        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            state = Path(tmp) / "state"
            di.select(state, "assistant", "p", load)
            hint = Path(".heurekai/identity.json")
            self.assertEqual(json.loads(hint.read_bytes()), {"profile": "assistant"})
            Path("sub").mkdir()
            with chdir("sub"):
                self.assertEqual(di.discover(state, load)["contact"], "@peer:test")
                Path(".git").mkdir()
                with self.assertRaises(ValueError):
                    di.discover(state, load)
                Path(".heurekai").mkdir()
                Path(".heurekai/identity.json").write_bytes(
                    Path("../.heurekai/identity.json").read_bytes()
                )
                with self.assertRaises(ValueError):
                    di.discover(state, load)
            hint.write_text('{"profile":"changed"}')
            with self.assertRaises(ValueError):
                di.discover(state, load)
            di.select(state, "assistant", None, load)
            di.unlink(state)
            with self.assertRaises(ValueError):
                di.discover(state, load)


class Channel(unittest.IsolatedAsyncioTestCase):
    async def test_real_stdio_notification(self):
        reads = 0

        async def handler(reader, writer):
            nonlocal reads
            request = json.loads(await reader.readline())
            if request["op"] == "identity":
                response = {"identity": "@me:test", "peer": "@peer:test"}
            else:
                reads += 1
                response = {
                    "untrusted_messages": [
                        {
                            "sender": "@peer:test",
                            "id": str(i),
                            "text": "untrusted payload",
                        }
                        for i in range(reads)
                    ]
                }
            writer.write(json.dumps({"ok": response}).encode() + b"\n")
            await writer.drain()
            writer.close()

        with tempfile.TemporaryDirectory() as tmp:
            sock = Path(tmp) / "sock"
            async with await asyncio.start_unix_server(handler, sock):
                proc = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-I",
                    str(Path(__file__).with_name("social_mcp.py")),
                    str(sock),
                    "--channel",
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                )
                try:

                    def send(**fields):
                        proc.stdin.write(
                            json.dumps({"jsonrpc": "2.0", **fields}).encode() + b"\n"
                        )

                    send(
                        id=1,
                        method="initialize",
                        params={
                            "clientInfo": {"name": "test", "version": "1"},
                            "protocolVersion": "2025-06-18",
                            "capabilities": {},
                        },
                    )
                    hello = json.loads(
                        await asyncio.wait_for(proc.stdout.readline(), 8)
                    )
                    self.assertEqual(
                        hello["result"]["capabilities"]["experimental"],
                        {"claude/channel": {}},
                    )
                    send(method="notifications/initialized")
                    msg = json.loads(await asyncio.wait_for(proc.stdout.readline(), 16))
                    self.assertEqual(reads, 2)
                    self.assertEqual(msg["method"], "notifications/claude/channel")
                    self.assertNotIn("untrusted payload", str(msg))
                finally:
                    proc.stdin.close()
                    await asyncio.wait_for(proc.wait(), 5)
