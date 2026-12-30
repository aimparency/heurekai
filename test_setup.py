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
            for label, status in (
                ("one", "connected"), ("two", "connected"), ("ignored", "pending"),
                ("blocked", "paused"), ("reported", "flagged"), ("duplicate", "connected"),
            ):
                data["contacts"][label] = {
                    "user": f"@{label}:test", "status": status, "room": f"!hidden-{label}",
                    "context": "private brief", "owner_notes": {"$event": "private note"},
                }
            data["contacts"]["alias"] = data["contacts"]["duplicate"]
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
                async def choices():
                    response = await c.call_tool("identity_status", {"include_contacts": True})
                    self.assertFalse(response.isError)
                    return json.loads(response.content[0].text)

                self.assertNotIn("approved_peers", await choices())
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

                self.assertNotIn("approved_peers", json.loads(result.content[0].text))
                roster = await choices()
                self.assertEqual(roster["profile"], "assistant")
                self.assertEqual(roster["approved_peers"], ["@one:test", "@two:test"])
                for private in ("hidden", "private brief", "private note", "$event", "@blocked:test"):
                    self.assertNotIn(private, str(roster))
                preview = await c.call_tool("identity_status", {"name": "other", "include_contacts": True})
                self.assertTrue(preview.isError)
                for denied in ("@ignored:test", "@blocked:test", "@duplicate:test"):
                    attempt = await c.call_tool("identity_use", {"name": "assistant", "peer": denied})
                    self.assertTrue(attempt.isError)
                chosen = roster["approved_peers"][0]
                picked = await c.call_tool("identity_use", {"name": roster["profile"], "peer": chosen})
                self.assertFalse(picked.isError)
                selected = await choices()
                self.assertEqual(selected["peer"], chosen)
                self.assertEqual(selected["peer_status"], "connected")
                self.assertEqual(selected["notifications"], "auto")
                self.assertNotIn("peer_status", roster)
                self.assertNotIn("peer_status", json.loads(picked.content[0].text))

                # Simulate another owner process updating the encrypted profile.
                for state_name in ("connected", "paused", "flagged"):
                    data["contacts"]["one"].update(status=state_name, notifications="manual")
                    saved = Fernet(key.read_bytes()).encrypt(json.dumps(data).encode())
                    (profile / "profile").write_bytes(saved)
                    selected = await choices()
                    self.assertEqual(selected["peer_status"], state_name)
                    self.assertEqual(selected["notifications"], "manual")
                    self.assertEqual(chosen in selected["approved_peers"], state_name == "connected")
                    self.assertNotIn("private brief", str(selected))
                    self.assertNotIn("private note", str(selected))
                    self.assertEqual((profile / "profile").read_bytes(), saved)
                (root / ".heurekai/identity.json").unlink()
                self.assertNotIn("approved_peers", await choices())
