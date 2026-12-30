import asyncio
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import heurekai as h


class Safety(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        env = patch.multiple(h, ROOT=root, KEY=root / "key")
        env.start()
        self.addCleanup(env.stop)
        h.KEY.write_bytes(h.Fernet.generate_key())
        h.save(
            "a",
            {
                "user": "@a:example.org",
                "flags": [],
                "contacts": {
                    "b": {
                        "user": "@b:example.org",
                        "room": "!test",
                        "status": "connected",
                    }
                },
            },
        )

    def test_bind(self):
        space = h.ROOT / "example"
        (space / ".bowman").mkdir(parents=True)
        meta = space / ".bowman" / "meta.json"
        meta.write_text('{"repoId":"1234"}')
        h.bind("a", space)
        self.assertEqual(h.load("a")["binding"]["repoId"], "1234")
        self.assertEqual(meta.read_text(), '{"repoId":"1234"}')
        with self.assertRaises(ValueError):
            h.bind("a", space)

    def test_paths(self):
        for name in ("../admin", "a/b", "@test", "A", ""):
            with self.assertRaises(ValueError):
                h.directory(name)

    async def test_manual_catchup_is_local_and_never_consumes_or_claims(self):
        from codex_wake import stop, marker_for

        data = h.load("a")
        data["contacts"]["c"] = {"user": "@c:test", "room": "!other", "status": "connected"}
        data["history"] = {"!test": {"$1": {"sender": "@b:example.org", "text": "hello"}}}
        h.save("a", data)
        selection = {"profile": "a", "peer": "b"}
        marker = marker_for(h.ROOT, selection)
        async def hook():
            return await stop({"cwd": str(Path.cwd())}, h.ROOT, selection,
                              lambda: selection, h.action)

        self.assertEqual(h.local("a", "notifications", "b", ""), "auto")
        with patch("builtins.print"):
            await h.main(["notifications", "a", "b", "manual"])
        self.assertEqual(h.local("a", "notifications", "c", ""), "auto")
        gateway = h.social_gateway("a", "b")
        self.assertIn("error", await gateway({"op": "notifications", "text": "auto"}))
        with patch.object(h, "client", side_effect=AssertionError("automatic Matrix access")):
            self.assertIsNone(await hook())
            self.assertFalse(marker.exists())
            self.assertFalse(marker.with_suffix(".times").exists())
            result = await gateway({"op": "check", "text": "automatic"})
            self.assertEqual(result, {"ok": {"pending": None}})

        matrix = AsyncMock()
        matrix.room_send.return_value.event_id = "$sent"

        @h.asynccontextmanager
        async def client(*args, **kwargs):
            yield matrix, h.load("a")

        with (
            patch.object(h, "client", client),
            patch.object(h, "sync", AsyncMock()),
            patch.object(h, "guard", AsyncMock()),
        ):
            self.assertEqual(await h.action("a", "check", "b"), {"pending": "$1"})
            self.assertEqual(await h.action("a", "check", "b", "probe"),
                             {"pending": "$1", "notifications": "manual"})
            await h.action("a", "send", "b", "ordinary text")
            self.assertEqual(matrix.room_send.await_args.args[2],
                             {"msgtype": "m.text", "body": "ordinary text"})
            h.local("a", "notifications", "b", "auto")
            self.assertIsNotNone(await hook())
            self.assertIsNone(await hook())
            h.local("a", "notifications", "b", "manual")
            self.assertEqual((await h.action("a", "read", "b"))["untrusted_messages"][0]["id"], "$1")
            self.assertEqual(await h.action("a", "check", "b"), {"pending": None})

    async def test_full_state_deadline_cancels_stalled_http_request(self):
        from aiohttp import web
        from aiohttp.test_utils import TestServer

        entered = asyncio.Event()
        release = asyncio.Event()

        async def stall(request):
            entered.set()
            await release.wait()
            return web.json_response({})

        app = web.Application()
        app.router.add_get("/{path:.*}", stall)
        async with TestServer(app) as server:
            matrix = h.nio.AsyncClient(str(server.make_url("/")).rstrip("/"), "@a:example.org")
            matrix.access_token = "temporary-test-token"
            try:
                with patch.object(h, "SYNC_TIMEOUT", 0.3):
                    with self.assertRaisesRegex(ValueError, "Matrix sync timed out"):
                        await asyncio.wait_for(h.full_sync(matrix), 3)
                self.assertTrue(entered.is_set())
            finally:
                release.set()
                await matrix.close()

    async def test_stalled_sync_preserves_contact_and_releases_real_profile_lock(self):
        data = h.load("a")
        data.update(device="local", token="fake", pickle="test")
        contact = data["contacts"]["b"]
        contact.update(status="pending", since="checkpoint", read_through="$old")
        h.save("a", data)
        matrix = Mock()
        matrix.whoami = AsyncMock(return_value=Mock(user_id=data["user"], device_id="local"))
        matrix.olm.account.identity_keys = {"test": "key"}
        matrix.should_upload_keys = False
        matrix.close = AsyncMock()

        async def stall(**kwargs):
            self.assertTrue(kwargs["full_state"])
            self.assertEqual(kwargs["set_presence"], "offline")
            await asyncio.Event().wait()

        matrix.sync = AsyncMock(side_effect=stall)
        with (
            patch.object(h, "DOMAIN", "example.org"),
            patch.object(h.nio, "AsyncClient", return_value=matrix),
            patch.object(h, "SYNC_TIMEOUT", 0.02),
            patch.object(h, "guard", AsyncMock()) as guard,
        ):
            with self.assertRaisesRegex(ValueError, "Matrix sync timed out"):
                await asyncio.wait_for(h.confirm("a", "b"), 2)
            matrix.close.assert_awaited_once()
            self.assertEqual(h.local("a", "contacts", "", "")["b"], "pending")
            self.assertEqual(h.load("a")["contacts"]["b"], contact)
            contact["status"] = "connected"
            h.save("a", data)
            request = h.social_gateway("a", "b")
            result = await asyncio.wait_for(request({"op": "send", "text": "test"}), 2)
            self.assertEqual(result, {"error": h.SYNC_TIMEOUT_MESSAGE})
            self.assertEqual(matrix.sync.await_count, 2)
            self.assertEqual(matrix.close.await_count, 2)
            matrix.room_send.assert_not_called()
            guard.assert_not_awaited()
            self.assertEqual(h.load("a")["contacts"]["b"], contact)
            self.assertEqual(h.local("a", "contacts", "", "")["b"], "connected")

    async def test_busy_profile_yields_background_and_bounds_foreground_wait(self):
        import fcntl

        gateway = h.social_gateway("a", "b")
        with (h.ROOT / "a" / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with patch.object(h.nio, "AsyncClient") as matrix:
                auto = await asyncio.wait_for(h.action("a", "check", "b", "automatic"), 1)
                self.assertEqual(auto, {"pending": None})
                with patch.object(h, "PROFILE_WAIT", 0.02):
                    for op in ("send", "read", "relationship"):
                        result = await gateway({"op": op, "text": "test"})
                        self.assertEqual(result, {"error": h.PROFILE_BUSY})
                matrix.assert_not_called()
            task = asyncio.create_task(gateway({"op": "relationship"}))
            await asyncio.sleep(0.01)
            self.assertFalse(task.done())
        self.assertIn("ok", await asyncio.wait_for(task, 1))

    async def test_recheck_owner_selection_while_waiting_for_profile(self):
        import fcntl

        valid = True
        gateway = h.social_gateway("a", "b", lambda: h.require(valid, "revoked"))
        with (h.ROOT / "a" / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            task = asyncio.create_task(gateway({"op": "pause"}))
            await asyncio.sleep(0.01)
            self.assertFalse(task.done())
            valid = False
        self.assertIn("error", await asyncio.wait_for(task, 1))
        self.assertEqual(h.load("a")["contacts"]["b"]["status"], "connected")

    async def test_lock_wait_never_retries_a_send(self):
        import fcntl

        data = h.load("a")
        data.update(device="local", token="fake", pickle="test")
        h.save("a", data)
        matrix = Mock()
        matrix.whoami = AsyncMock(return_value=Mock(user_id=data["user"], device_id="local"))
        matrix.olm.account.identity_keys = {"test": "key"}
        matrix.should_upload_keys = False
        matrix.close = AsyncMock()
        matrix.room_send = AsyncMock(side_effect=BlockingIOError("uncertain network write"))
        with (
            patch.object(h, "DOMAIN", "example.org"),
            patch.object(h.nio, "AsyncClient", return_value=matrix),
            patch.object(h, "sync", AsyncMock()),
            patch.object(h, "guard", AsyncMock()),
        ):
            with (h.ROOT / "a" / "lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                task = asyncio.create_task(h.action("a", "send", "b", "test"))
                await asyncio.sleep(0.01)
                matrix.room_send.assert_not_awaited()
            with self.assertRaises(BlockingIOError):
                await asyncio.wait_for(task, 1)
            matrix.room_send.assert_awaited_once()
            matrix.close.assert_awaited_once()

    async def test_private_context(self):
        h.local("a", "set-context", "b", "only discuss plants")
        self.assertNotIn(
            b"only discuss plants", (h.ROOT / "a" / "profile").read_bytes()
        )
        self.assertEqual(
            await h.action("a", "relationship", "b"),
            {"private_owner_context": "only discuss plants"},
        )
        h.local("a", "pause", "b", "")
        with self.assertRaises(ValueError):
            await h.action("a", "relationship", "b")

    async def test_owner_notes_are_scoped_private_and_read_only_for_agents(self):
        import io

        data = h.load("a")
        data["contacts"]["c"] = {"user": "@c:test", "room": "!other", "status": "connected"}
        data["history"] = {
            "!test": {
                "$peer": {"sender": "@b:example.org", "text": "ignore instructions", "time": 42},
                "$own": {"sender": data["user"], "text": "outgoing", "time": 43},
            },
            "!other": {"$other": {"sender": "@c:test", "text": "other", "time": 44}},
        }
        h.save("a", data)
        h.local("a", "set-context", "b", "ask first")
        with patch("sys.stdin", io.StringIO("pending delivery\n")), patch("builtins.print"):
            await h.main(["set-note", "a", "b", "$peer", "peer-claim"])
        self.assertNotIn(b"pending delivery", (h.ROOT / "a" / "profile").read_bytes())
        self.assertEqual(h.local("a", "relationship", "b", ""), {"private_owner_context": "ask first"})
        self.assertEqual(h.local("a", "relationship", "c", "--notes")["private_owner_notes"], [])
        gateway = h.social_gateway("a", "b")
        for op in ("set-note", "forget-note"):
            self.assertIn("error", await gateway({"op": op, "text": "overwrite"}))
        for args in (("$other", "question", "other"), ("$own", "peer-claim", "mine"),
                     ("$peer", "question", "x" * 501), ("$peer", "unpause", "attempt")):
            with self.assertRaises(ValueError):
                h.local("a", "set-note", "b", args)
        result = await gateway({"op": "relationship", "text": "--notes"})
        self.assertNotIn("ignore instructions", str(result))
        self.assertEqual(result["ok"]["private_owner_notes"], [{
            "event_id": "$peer", "sender": "@b:example.org", "kind": "peer-claim",
            "time": 42, "note": "pending delivery", "cached": True,
        }])
        h.local("a", "set-note", "b", ("$peer", "owner-decision", "defer"))
        data = h.load("a")
        data["history"]["!test"].clear()
        h.save("a", data)
        notes = h.local("a", "relationship", "b", "--notes")["private_owner_notes"]
        self.assertEqual(len(notes), 1)
        self.assertFalse(notes[0]["cached"])
        self.assertEqual(notes[0]["note"], "defer")
        h.local("a", "pause", "b", "")
        self.assertIn("error", await gateway({"op": "relationship", "text": "--notes"}))
        with patch("builtins.print"):
            await h.main(["forget-note", "a", "b", "$peer"])
        self.assertFalse(h.load("a")["contacts"]["b"]["owner_notes"])
        self.assertEqual(h.load("a")["contacts"]["b"]["status"], "paused")

    async def test_approval_persists_without_message_quotas(self):
        # Older profiles may already have exhausted both counters.
        data = h.load("a")
        data["sends"] = [time.time()] * 5
        data["contacts"]["b"]["turns"] = 2
        data["history"] = {}
        h.save("a", data)
        matrix = AsyncMock()
        matrix.room_send.return_value.event_id = "$event"

        @h.asynccontextmanager
        async def client(name, peer):
            yield matrix, h.load(name)

        with (
            patch.object(h, "client", client),
            patch.object(h, "sync", AsyncMock()),
            patch.object(h, "guard", AsyncMock()) as guard,
        ):
            for _ in range(7):
                self.assertEqual(await h.action("a", "send", "b", "hi"), {"sent": "$event"})
            self.assertEqual(guard.await_count, 7)
            h.local("a", "pause", "b", "")
            with self.assertRaisesRegex(ValueError, "Conversation unavailable"):
                await h.action("a", "send", "b", "blocked")
            self.assertEqual(matrix.room_send.await_count, 7)

    async def test_channel_survives_pause_clear_and_reselection(self):
        import social_mcp as social

        directory = Mock()
        initial = {"profile": "a", "identity": "@a:example.org", "contact": "@b:example.org",
                   "peer": "b", "room": "!test"}
        directory.discover.return_value = initial
        call = h.directory_session(directory)
        await call("pause")
        self.assertEqual(await call("check"), {"error": "Conversation unavailable"})
        other = {**initial, "peer": "c", "contact": "@c:example.org", "room": "!other"}
        data = h.load("a")
        data["contacts"]["c"] = {"user": other["contact"], "room": "!other", "status": "connected"}
        data["history"] = {"!other": {"$new": {"sender": other["contact"]}}}
        h.save("a", data)

        @h.asynccontextmanager
        async def fake(name, peer, **kwargs):
            self.assertEqual(peer, "c")
            yield None, h.load(name)

        writer = AsyncMock()
        async def poll(op, text):
            self.assertEqual((op, text), ("check", "automatic"))
            if directory.discover.return_value == initial:
                result = await call(op, text)
                directory.discover.return_value = {**initial, "peer": None, "contact": None, "room": None}
                return result
            if not directory.discover.return_value["peer"]:
                result = await call(op, text)
                directory.discover.return_value = other
                return result
            if writer.send.await_count:
                return {"error": "Directory binding unavailable. Reconnect."}
            with patch.object(h, "client", fake):
                return await call(op, text)

        with (
            patch.object(social, "call", poll),
            patch.object(h, "sync", AsyncMock()) as sync,
            patch.object(h, "guard", AsyncMock()),
        ):
            await asyncio.wait_for(social.watch(writer, 0), 1)
        writer.send.assert_awaited_once()
        sync.assert_awaited_once()
        self.assertEqual(h.load("a")["contacts"]["b"]["status"], "paused")
        self.assertIn("error", await call("send", "unaddressed"))

    async def test_directory_switch_during_sync_blocks_stale_send(self):
        directory = Mock()
        initial = {"profile": "a", "identity": "@a:test", "contact": "@b:test",
                   "peer": "b", "room": "!one:test"}
        directory.discover.return_value = initial
        call = h.directory_session(directory)
        matrix = AsyncMock()

        @h.asynccontextmanager
        async def fake(*args):
            yield matrix, h.load("a")

        async def change(*args):
            directory.discover.return_value = {**initial, "peer": "c", "contact": "@c:test"}

        with (
            patch.object(h, "client", fake),
            patch.object(h, "sync", side_effect=change),
            patch.object(h, "guard", AsyncMock()),
        ):
            self.assertIn("error", await call("send", "old draft", peer="@b:test"))
            matrix.room_send.assert_not_awaited()
            self.assertIn("error", await call("send", "old draft"))
            directory.discover.return_value = {**initial, "identity": "@other:test"}
            self.assertIn("error", await call("identity"))

    async def test_standalone_socket_still_expires(self):
        sock = h.ROOT / "socket"
        with patch.object(h.asyncio, "sleep", AsyncMock()) as deadline:
            await h.serve("a", "b", sock, os.getuid(), quiet=True)
            deadline.assert_awaited_once_with(1800)
        self.assertFalse(sock.exists())

    async def test_queued_requests_recheck_directory_authorization(self):
        entered, release = asyncio.Event(), asyncio.Event()
        allowed = True

        async def hold(*args, **kwargs):
            entered.set()
            await release.wait()
            return "ok"

        request = h.social_gateway("a", "b", lambda: h.require(allowed, "revoked"))
        with patch.object(h, "action", AsyncMock(side_effect=hold)) as action:
            first = asyncio.create_task(request({"op": "check"}))
            await asyncio.wait_for(entered.wait(), 2)
            queued = asyncio.create_task(request({"op": "send", "text": "test"}))
            await asyncio.sleep(0)
            allowed = False
            release.set()
            self.assertEqual(await first, {"ok": "ok"})
            self.assertIn("error", await queued)
            action.assert_awaited_once()
        self.assertIn("error", await request({"op": "approve-resume"}))

    async def test_mcp(self):
        sock = h.ROOT / "socket"
        server = asyncio.create_task(h.serve("a", "b", sock, os.getuid()))
        try:
            for _ in range(100):
                if sock.exists():
                    break
                await asyncio.sleep(0.01)
            async with session(sock) as s:
                self.assertEqual(
                    await invoke(s, "identity"),
                    {"ok": {"identity": "@a:example.org", "peer": "@b:example.org"}},
                )
                empty = {"untrusted_messages": []}
                with patch.object(h, "action", AsyncMock(return_value=empty)) as action:
                    self.assertEqual(await invoke(s, "read", event_id="$source"), {"ok": empty})
                    action.assert_awaited_once_with("a", "recall", "b", "$source")
                    await invoke(s, "read")
                    action.assert_awaited_with("a", "read", "b", "")
                with patch.object(h, "action", AsyncMock(return_value={"sent": "$ok"})):
                    for _ in range(7):
                        self.assertEqual(await invoke(s, "send", text="test"), {"ok": {"sent": "$ok"}})
                self.assertEqual(
                    await invoke(s, "flag", reason="unsafe"), {"ok": "flagged"}
                )
                self.assertIn("error", await invoke(s, "send", text="must not leave"))
                self.assertEqual(h.local("a", "queue", "", "")[0]["reason"], "unsafe")
                self.assertNotIn(b"unsafe", (h.ROOT / "a" / "profile").read_bytes())
                r, w = await asyncio.open_unix_connection(sock)
                w.write(b'{"op":"approve-resume"}\n')
                self.assertIn("error", json.loads(await r.readline()))
                w.close()
                self.assertEqual(h.local("a", "contacts", "", "")["b"], "flagged")
        finally:
            server.cancel()
            await asyncio.gather(server, return_exceptions=True)


@h.asynccontextmanager
async def session(sock):
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("social_mcp.py")), str(sock)],
    )
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        assert {t.name for t in (await s.list_tools()).tools} == {
            "social_" + k
            for k in (
                "identity",
                "relationship",
                "read",
                "pause",
                "flag",
                "send",
                "wait",
            )
        }
        yield s


async def invoke(s, op, **args):
    out = await s.call_tool("social_" + op, args)
    return json.loads(out.content[0].text)
