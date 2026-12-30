import asyncio
import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import heurekai as h
import social_mcp as social


class Unread(unittest.IsolatedAsyncioTestCase):
    async def test_only_read_acknowledges(self):
        history = {
            "1": {"sender": "peer", "text": "private"},
            "2": {"sender": "me", "text": "outgoing"},
        }
        data = {
            "history": {"room": history},
            "contacts": {"p": {"user": "peer", "room": "room", "status": "connected"}},
        }

        @asynccontextmanager
        async def fake(*args):
            yield None, data

        with (
            patch.object(h, "client", fake),
            patch.object(h, "guard", AsyncMock()),
            patch.object(h, "sync", AsyncMock()),
            patch.object(h, "save"),
        ):
            for _ in range(2):
                self.assertEqual(await h.action("me", "check", "p"), {"pending": "1"})
            await h.action("me", "read", "p")
            history["3"] = {"sender": "me", "text": "again"}
            self.assertEqual(await h.action("me", "check", "p"), {"pending": None})
            history["4"] = {"sender": "peer", "text": "reply"}
            self.assertEqual(await h.action("me", "check", "p"), {"pending": "4"})

    async def test_cli_event_id_is_opt_in(self):
        selected = {"profile": "me", "peer": "peer"}
        with (
            patch.object(h, "DOMAIN", "example.org"),
            patch("directory_identity.discover", return_value=selected),
            patch.object(h, "action", AsyncMock(return_value={"pending": "$id"})) as call,
            patch("builtins.print") as output,
        ):
            await h.main(["check"])
            output.assert_called_with('{"unread": true}')
            await h.main(["check", "--event-id"])
            output.assert_called_with('{"unread": true, "pending": "$id"}')
            call.assert_awaited_with("me", "check", "peer")

    async def test_wait(self):
        with patch.object(
            social,
            "call",
            AsyncMock(
                side_effect=[{"ok": {"pending": None}}, {"ok": {"pending": "id"}}]
            ),
        ):
            self.assertEqual(await social.social_wait(0), {"unread": False})
            self.assertEqual(await social.social_wait(), {"unread": True})
            self.assertIn("error", await social.social_wait(50))

    async def test_channel_deduplicates_and_stops(self):
        writer = AsyncMock()
        values = [{"ok": {"pending": x}} for x in ("hello", "hello", None)]
        values.append({"error": "Conversation unavailable"})
        with patch.object(social, "call", AsyncMock(side_effect=values)):
            await asyncio.wait_for(social.watch(writer, 0), 2)
        writer.send.assert_awaited_once()
