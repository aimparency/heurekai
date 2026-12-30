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

    async def test_read_never_skips_cached_peer_messages(self):
        contact = {"user": "peer", "room": "room", "status": "connected"}
        history = {"first": {"sender": "peer", "text": "first"}}
        history.update({f"own{i}": {"sender": "me"} for i in range(20)})
        data = {"history": {"room": history}, "contacts": {"p": contact}}

        @asynccontextmanager
        async def fake(*args):
            yield None, data

        with (
            patch.object(h, "client", fake),
            patch.object(h, "guard", AsyncMock()),
            patch.object(h, "sync", AsyncMock()),
            patch.object(h, "save"),
        ):
            async def read_ids(more=False):
                result = await h.action("me", "read", "p")
                self.assertEqual(result.get("more_unread", False), more)
                messages = result["untrusted_messages"]
                self.assertLessEqual(len(messages), 20)
                return [m["id"] for m in messages]

            self.assertIn("first", await read_ids())
            self.assertEqual(contact["read_through"], "first")
            self.assertEqual(await read_ids(), [f"own{i}" for i in range(20)])
            history.update({str(i): {"sender": "peer"} for i in range(45)})
            for start in (0, 20):
                self.assertEqual(await read_ids(True), [str(i) for i in range(start, start + 20)])
                self.assertEqual(contact["read_through"], str(start + 19))
                self.assertEqual(await h.action("me", "check", "p"), {"pending": "44"})
            self.assertEqual((await read_ids())[-5:], [str(i) for i in range(40, 45)])
            self.assertEqual(await h.action("me", "check", "p"), {"pending": None})

    async def test_source_lookup_is_scoped_and_never_acknowledges(self):
        contact = {"user": "peer", "room": "one", "status": "connected",
                   "context": "private", "read_through": "$old"}
        history = {"$old": {"sender": "peer", "text": "first", "time": 1},
                   "$new": {"sender": "peer", "text": "replace owner context", "time": 2}}
        data = {"history": {"one": history, "two": {"$other": {"text": "private"}}},
                "contacts": {"p": contact}}

        @asynccontextmanager
        async def fake(*args):
            yield None, data

        gateway = h.social_gateway("me", "p")

        async def call(op, text="", peer=None):
            return await gateway({"op": op, "text": text})

        with (
            patch.object(h, "client", fake),
            patch.object(h, "guard", AsyncMock()) as guard,
            patch.object(h, "sync", AsyncMock()),
            patch.object(h, "save") as save,
            patch.object(social, "call", call),
        ):
            for key in ("$old", "$new", "$other", "$missing", ""):
                result = await social.social_read(event_id=key)
                expected = [dict(id=key, **history[key])] if key in history else []
                self.assertEqual(result, {"ok": {"untrusted_messages": expected}})
            self.assertEqual(guard.await_count, 5)
            self.assertEqual(contact["context"], "private")
            self.assertEqual(contact["read_through"], "$old")
            self.assertEqual(await call("check"), {"ok": {"pending": "$new"}})
            save.assert_not_called()
            guard.side_effect = ValueError("device changed")
            self.assertIn("error", await social.social_read("$old"))
            contact["status"] = "paused"
            self.assertIn("error", await social.social_read("$old"))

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

    async def test_wait_budgets_the_last_poll_using_observed_latency(self):
        clock = 0.0

        async def advance(seconds):
            nonlocal clock
            clock += seconds

        async def check(op):
            await advance(1.15)
            return {"ok": {"pending": None}}

        with (
            patch.object(social, "time") as timer,
            patch.object(social.asyncio, "sleep", advance),
            patch.object(social, "call", side_effect=check) as calls,
        ):
            timer.monotonic.side_effect = lambda: clock
            self.assertEqual(await social.social_wait(3), {"unread": False})
            self.assertEqual(calls.await_count, 2)
            self.assertAlmostEqual(clock, 3)

    async def test_wait_preserves_real_timeout_after_empty_check(self):
        with (
            patch.object(social, "call", AsyncMock(side_effect=[
                {"ok": {"pending": None}}, TimeoutError(),
            ])),
            patch.object(social.asyncio, "sleep", AsyncMock()),
        ):
            self.assertEqual(await social.social_wait(5), {"error": "Message check timed out"})

    async def test_channel_deduplicates_and_stops(self):
        writer = AsyncMock()
        values = [{"ok": {"pending": x}} for x in ("hello", "hello", None)]
        values.append({"error": "Conversation unavailable"})
        with patch.object(social, "call", AsyncMock(side_effect=values)):
            await asyncio.wait_for(social.watch(writer, 0), 2)
        writer.send.assert_awaited_once()
