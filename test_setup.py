import json
import sys
import tempfile
import unittest
from pathlib import Path

from cryptography.fernet import Fernet
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class Setup(unittest.IsolatedAsyncioTestCase):
    async def test_setup_in_empty_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "profiles"
            root = Path(tmp) / "workspace"
            root.mkdir()
            key = Path(tmp) / "key"
            key.write_bytes(Fernet.generate_key())
            profile = state / "assistant"
            profile.mkdir(parents=True)
            data = {"user": "@assistant:example.org", "token": "hidden", "contacts": {}}
            (profile / "profile").write_bytes(
                Fernet(key.read_bytes()).encrypt(json.dumps(data).encode())
            )
            grant = json.dumps(["example.org", "hidden-grant", 3]).encode()
            (state / ".registration-example.org").write_bytes(
                Fernet(key.read_bytes()).encrypt(grant)
            )
            params = StdioServerParameters(
                command=sys.executable,
                args=[
                    "-I",
                    str(Path(__file__).with_name("heurekai.py")),
                    "mcp",
                    "--setup",
                ],
                cwd=root,
                env={
                    "HEUREKAI_HOME": str(state),
                    "HEUREKAI_KEY": str(key),
                    "HEUREKAI_DOMAIN": "example.org",
                },
            )
            async with stdio_client(params) as (r, w), ClientSession(r, w) as c:
                await c.initialize()
                self.assertEqual(
                    {t.name for t in (await c.list_tools()).tools},
                    {"identity_status", "identity_use"},
                )
                status = await c.call_tool("identity_status", {"name": "new"})
                allowance = json.loads(status.content[0].text)["registration"]
                self.assertEqual(allowance["estimated_remaining"], 3)
                self.assertIn("warning", allowance)
                self.assertNotIn("hidden-grant", str(status))
                self.assertEqual(
                    json.loads(status.content[0].text)["address"],
                    "@heurekai-new:example.org",
                )
                self.assertTrue(
                    (await c.call_tool("identity_use", {"name": "new"})).isError
                )
                self.assertFalse((state / "new").exists())
                result = await c.call_tool("identity_use", {"name": "assistant"})
                self.assertFalse(result.isError)
                self.assertEqual(
                    json.loads(result.content[0].text)["identity"], data["user"]
                )
                self.assertNotIn("hidden", str(result))
                self.assertEqual(
                    json.loads((root / ".heurekai/identity.json").read_text()),
                    {"profile": "assistant"},
                )
                self.assertTrue(
                    (
                        await c.call_tool(
                            "identity_use", {"name": "other", "create": True}
                        )
                    ).isError
                )
