import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from codex_wake import NOTICE, Codex, EndWatch, tick


class Wake(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.marker = Path(tmp.name) / "event"
        self.codex = AsyncMock()
        self.codex.idle.return_value = True
        self.codex.call.return_value = {"turn": {"id": "test-turn", "status": "inProgress"}}
        self.pending = AsyncMock(return_value="UNTRUSTED EVENT")
        self.validate = Mock()

    def poll(self):
        return tick(self.codex, "thread", self.pending, self.marker, self.validate)

    async def test_idle_only_once_per_event_and_no_peer_content(self):
        self.assertEqual(await self.poll(), "notified")
        self.assertEqual(await self.poll(), "already notified")
        self.codex.call.assert_awaited_once_with(
            "turn/start",
            {
                "threadId": "thread",
                "input": [{"type": "text", "text": NOTICE, "text_elements": []}],
            },
        )
        self.assertNotIn("UNTRUSTED", self.marker.read_text() + NOTICE)
        self.pending.return_value = "next"
        self.assertEqual(await self.poll(), "notified")

    async def test_no_message_or_active_turn(self):
        self.pending.return_value = None
        self.assertEqual(await self.poll(), "quiet")
        self.codex.idle.return_value = False
        self.assertEqual(await self.poll(), "busy")
        self.pending.assert_awaited_once()
        self.codex.call.assert_not_called()

    async def test_thread_becomes_busy_or_selection_changes_during_sync(self):
        self.codex.idle.side_effect = [True, False, True, True]
        self.assertEqual(await self.poll(), "busy")
        self.validate.side_effect = [None, EndWatch()]
        with self.assertRaises(EndWatch):
            await self.poll()
        self.assertFalse(self.marker.exists())
        self.codex.call.assert_not_called()

    async def test_never_retry_uncertain_turn(self):
        self.codex.call.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            await self.poll()
        self.assertEqual(await self.poll(), "already notified")
        self.codex.call.assert_awaited_once()

    async def test_latest_notice_identifies_only_the_current_claim(self):
        from codex_wake import last_notice

        self.setup_stop()
        self.assertEqual(last_notice(self.marker), "no recorded claim")
        await self.hook()
        self.assertEqual(last_notice(self.marker, self.pending.return_value),
                         "event matches, Stop notice prepared")
        self.pending.return_value = "$private"
        self.assertEqual(await self.poll(), "notified")
        self.assertEqual(last_notice(self.marker, "$private"),
                         "event matches, Codex accepted turn/start")
        self.assertEqual(last_notice(self.marker, "$other"),
                         "different event claimed most recently")
        outcome = self.marker.with_suffix(".outcome")
        self.assertNotIn("$private", outcome.read_text())
        self.assertNotIn("test-turn", outcome.read_text())
        outcome.write_text("bad data")
        self.assertEqual(last_notice(self.marker), "claimed, delivery unconfirmed")
        outcome.unlink()
        self.assertEqual(last_notice(self.marker), "claimed, delivery unconfirmed")

    async def test_failed_or_unknown_response_does_not_confirm_or_retry(self):
        from codex_wake import last_notice

        for idx, reply in enumerate(({}, {"turn": {"id": "t", "status": "failed"}}, None)):
            self.pending.return_value = str(idx)
            self.codex.call.return_value = reply
            self.assertEqual(await self.poll(), "unconfirmed")
            self.assertEqual(last_notice(self.marker), "claimed, delivery unconfirmed")
            self.assertEqual(await self.poll(), "already notified")

    async def test_target_validation(self):
        codex = Codex(AsyncMock())
        thread = {
            "id": "id",
            "cwd": str(Path.cwd()),
            "status": {"type": "idle"},
            "canAcceptDirectInput": True,
        }
        codex.call = AsyncMock(return_value={"thread": thread})
        self.assertTrue(await codex.idle("id"))
        for change in (
            {"id": "other"},
            {"cwd": "/"},
            {"status": {"type": "notLoaded"}},
            {"canAcceptDirectInput": False},
        ):
            codex.call.return_value = {"thread": {**thread, **change}}
            with self.assertRaises(EndWatch):
                await codex.idle("id")

    async def test_probe_verifies_identity_without_reading_the_conversation(self):
        codex = Codex(AsyncMock())
        selected = {"identity": "@a:test", "contact": "@b:test"}
        tools = {"social_identity": {}, "social_read": {}, "social_wait": {}}
        catalog = {"data": [{"name": "heurekai", "tools": tools}]}
        result = {"content": [{"text": '{"ok":{"identity":"@a:test","peer":"@b:test"}}'}]}
        codex.call = AsyncMock(side_effect=[catalog, result])
        await codex.verify_mcp("target", selected)
        self.assertEqual(codex.call.await_count, 2)
        codex.call.assert_awaited_with("mcpServer/tool/call", {
            "threadId": "target", "server": "heurekai",
            "tool": "social_identity", "arguments": {},
        })
        with self.assertRaisesRegex(EndWatch, "mismatch"):
            codex.call.side_effect = [catalog, result]
            await codex.verify_mcp("target", {**selected, "contact": "@other:test"})
        for failed in (EndWatch("Transport closed"), {"isError": True},
                       {"content": [{"text": "invalid"}]}, {"content": []}):
            codex.call.side_effect = [catalog, failed]
            with self.assertRaisesRegex(EndWatch, "identity check failed"):
                await codex.verify_mcp("target", selected)
        del tools["social_wait"]
        codex.call.side_effect = [catalog]
        with self.assertRaisesRegex(EndWatch, "Incomplete"):
            await codex.verify_mcp("target", selected)
        codex.call.side_effect = [{"data": []}]
        with self.assertRaisesRegex(EndWatch, "named heurekai"):
            await codex.verify_mcp("target", selected)

    async def test_source_comparison_is_optional_and_keeps_identity_checks(self):
        import json

        selected = {"identity": "@a:test", "contact": "@b:test"}
        codex = Codex(AsyncMock())
        for supported, version, expected in (
            (False, None, "comparison unavailable"),
            (True, None, "comparison unavailable"),
            (True, "local", "matches local CLI"),
            (True, "different", "differs from local CLI"),
        ):
            properties = {"include_version": {"type": "boolean"}} if supported else {}
            tools = {
                "social_identity": {"inputSchema": {"properties": properties}},
                "social_read": {}, "social_wait": {},
            }
            catalog = {"data": [{"name": "heurekai", "tools": tools}]}
            pair = {"identity": "@a:test", "peer": "@b:test"}
            if supported:
                pair["directory_version"] = version
            result = {"content": [{"text": json.dumps({"ok": pair})}]}
            codex.call = AsyncMock(side_effect=[catalog, result])
            report = await codex.verify_mcp("target", selected, local_version="local")
            self.assertIn(expected, report)
            self.assertEqual(codex.call.await_count, 2)
            self.assertEqual(codex.call.await_args.args[1]["arguments"],
                             {"include_version": True} if supported else {})
            codex.call.side_effect = [catalog, result]
            with self.assertRaisesRegex(EndWatch, "mismatch"):
                await codex.verify_mcp("target", {**selected, "contact": "other"},
                                       local_version="local")

    def setup_stop(self):
        from codex_wake import marker_for

        self.state = self.marker.parent
        self.selection = {"profile": "one", "peer": "two"}
        self.marker = marker_for(self.state, self.selection)
        self.action = AsyncMock(return_value={"pending": self.pending.return_value})

    async def hook(self, *, during_continuations=False, **extra):
        from codex_wake import stop

        event = {"cwd": str(Path.cwd()), **extra}
        return await stop(
            event, self.state, self.selection, lambda: self.selection, self.action,
            during_continuations=during_continuations,
        )

    async def test_probe_reports_listener_and_eligibility_without_claiming(self):
        import time
        from codex_wake import eligibility, listener_lock, listener_status

        self.setup_stop()
        with listener_lock(self.marker, "one"):
            self.assertEqual(listener_status(self.marker, "one"), "this thread")
            self.assertEqual(listener_status(self.marker, "two"), "another or unknown thread")
        self.assertEqual(listener_status(self.marker, "one"), "not running")

        def status(event):
            return eligibility(self.marker, event, time.time())[0]

        self.assertEqual(status("first"), "eligible")
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.marker.with_suffix(".times").exists())
        for i in range(5):
            self.action.return_value = {"pending": str(i)}
            self.assertIsNotNone(await self.hook())
            self.assertEqual(status(str(i)), "already notified")
        self.assertEqual(status("next"), "cooldown")

    async def test_only_watched_thread_can_claim_until_listener_exits(self):
        from codex_wake import listener_lock

        self.setup_stop()
        with listener_lock(self.marker, "target"):
            with self.assertRaises(BlockingIOError):
                with listener_lock(self.marker, "other"):
                    self.fail("duplicate listener")
            self.assertIsNone(await self.hook())
            self.assertIsNone(await self.hook(session_id="other"))
            self.action.assert_not_called()
            self.assertIsNotNone(await self.hook(session_id="target"))
            self.assertEqual(await self.poll(), "already notified")
        self.action.return_value = {"pending": "later"}
        self.assertIsNotNone(await self.hook(session_id="other"))

    async def test_listener_started_during_stop_sync(self):
        from contextlib import ExitStack
        from codex_wake import listener_lock

        self.setup_stop()
        with ExitStack() as stack:
            async def sync(*args):
                stack.enter_context(listener_lock(self.marker, "target"))
                return {"pending": "event"}

            self.action.side_effect = sync
            with self.assertRaises(EndWatch):
                await self.hook(session_id="other")
            self.assertFalse(self.marker.exists())
            self.assertFalse(self.marker.with_suffix(".times").exists())

    async def test_shared_claim_both_orders_and_recursion(self):
        self.setup_stop()
        self.assertIsNone(await self.hook(stop_hook_active=True))
        self.assertIsNone(await self.hook(cwd="/unrelated"))
        self.action.assert_not_called()
        self.assertEqual(await self.hook(), {"decision": "block", "reason": NOTICE})
        self.assertEqual(await self.poll(), "already notified")
        self.codex.call.assert_not_called()
        self.pending.return_value = "next"
        self.action.return_value = {"pending": "next"}
        self.assertEqual(await self.poll(), "notified")
        self.assertIsNone(await self.hook())

    async def test_opt_in_continuation_checks_only_notify_for_fresh_events(self):
        self.setup_stop()
        opts = {"stop_hook_active": True, "during_continuations": True}
        self.action.return_value = {"pending": None}
        self.assertIsNone(await self.hook())
        self.action.return_value = {"pending": self.pending.return_value}
        self.assertIsNone(await self.hook(**opts, cwd="/unrelated"))
        self.assertEqual(await self.hook(**opts), {"decision": "block", "reason": NOTICE})
        for _ in range(12):
            self.assertIsNone(await self.hook(**opts))
        self.assertEqual(await self.poll(), "already notified")
        self.action.return_value = {"pending": "another"}
        self.assertEqual(await self.hook(**opts), {"decision": "block", "reason": NOTICE})
        self.assertIsNone(await self.hook(**opts))
        self.codex.call.assert_not_called()

    async def test_continuations_share_the_automatic_turn_limit(self):
        self.setup_stop()
        for i in range(6):
            self.action.return_value = {"pending": str(i)}
            notice = await self.hook(stop_hook_active=True, during_continuations=True)
            self.assertEqual(bool(notice), i < 5)

    async def test_concurrent_stop_skips_inflight_claim(self):
        self.setup_stop()

        async def sync():
            self.assertIsNone(await self.hook())
            self.action.assert_not_called()
            return "event"

        self.pending.side_effect = sync
        self.assertEqual(await self.poll(), "notified")

    async def test_shared_cooldown_defers_without_consuming_event(self):
        from unittest.mock import patch

        self.setup_stop()
        with patch("codex_wake.time.time", return_value=1000):
            self.assertIsNotNone(await self.hook())
            for i in range(4):
                self.pending.return_value = str(i)
                self.assertEqual(await self.poll(), "notified")
            self.pending.return_value = "later"
            self.assertEqual(await self.poll(), "cooldown")
        with patch("codex_wake.time.time", return_value=1601):
            self.assertEqual(await self.poll(), "notified")

    def test_client_exit(self):
        import subprocess
        import sys

        from codex_wake import client_guard

        with subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"]
        ) as client:
            try:
                guard = client_guard(client.pid)
                guard()
            finally:
                client.terminate()
        with self.assertRaises(EndWatch):
            guard()


class FollowSelection(unittest.IsolatedAsyncioTestCase):
    async def test_switch_while_syncing_pause_and_revisit_over_unix_socket(self):
        import asyncio
        import json
        import os
        import uuid
        from unittest.mock import patch

        from aiohttp import web
        from codex_wake import listener_status, marker_for, watch

        thread = str(uuid.uuid4())
        owner = {"profile": "one", "identity": "@one:test"}
        a, b = [{**owner, "peer": p, "contact": f"@{p}:test"} for p in ("a", "b")]
        paused = {**owner, "peer": None, "contact": None}
        current = a
        checks, turns, verified = [], [], []

        async def action(profile, op, peer, mode):
            nonlocal current
            self.assertEqual((profile, op, mode), ("one", "check", "automatic"))
            self.assertEqual(listener_status(marker_for(root, current), thread), "this thread")
            checks.append(peer)
            if len(checks) == 1:
                current = b  # Old event must never be claimed.
            elif len(checks) == 4:
                current = {**a, "identity": "@different:test"}
            return {"pending": "synthetic-" + peer}

        async def handler(request):
            nonlocal current
            ws = web.WebSocketResponse()
            await ws.prepare(request)
            async for message in ws:
                data = message.json()
                method = data["method"]
                if "id" not in data:
                    continue
                result = {}
                if method == "mcpServerStatus/list":
                    tools = dict.fromkeys(("social_identity", "social_read", "social_wait"))
                    result = {"data": [{"name": "heurekai", "tools": tools}]}
                elif method == "mcpServer/tool/call":
                    verified.append(current["peer"])
                    pair = {"identity": current["identity"], "peer": current["contact"]}
                    result = {"content": [{"text": json.dumps({"ok": pair})}]}
                elif method == "thread/read":
                    result = {"thread": {"id": thread, "cwd": str(Path.cwd()),
                              "status": {"type": "idle"}, "canAcceptDirectInput": True}}
                    if current == paused:
                        current = a
                elif method == "turn/start":
                    turns.append((current["peer"], data["params"]["input"][0]["text"]))
                    result = {"turn": {"id": "test", "status": "inProgress"}}
                    current = paused if current == b else b
                await ws.send_json({"id": data["id"], "result": result})
            return ws

        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, CODEX_HOME=tmp), \
                patch("codex_wake.POLL_INTERVAL", 0):
            root = Path(tmp)
            socket = root / "app-server-control/app-server-control.sock"
            socket.parent.mkdir()
            app = web.Application()
            app.router.add_get("/", handler)
            runner = web.AppRunner(app)
            await runner.setup()
            try:
                await web.UnixSite(runner, str(socket)).start()
                await asyncio.wait_for(watch(thread, root, a, lambda: current, action,
                                             follow_selection=True), 5)
            finally:
                await runner.cleanup()
            self.assertEqual(checks, ["a", "b", "a", "b"])
            self.assertEqual(verified, ["a", "b", "a", "b"])
            self.assertEqual(turns, [("b", NOTICE), ("a", NOTICE)])
            for peer in (a, b):
                marker = marker_for(root, peer)
                self.assertEqual(listener_status(marker, thread), "not running")
                self.assertEqual(len(json.loads(marker.with_suffix(".times").read_text())), 1)

    async def test_fixed_listener_and_conflicting_listener_stop_without_sync(self):
        import uuid
        from codex_wake import listener_lock, marker_for, watch

        thread = str(uuid.uuid4())
        a = {"profile": "p", "identity": "@p:test", "peer": "a"}
        b = {**a, "peer": "b"}
        action = AsyncMock()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            await watch(thread, root, a, lambda: b, action)
            with listener_lock(marker_for(root, b), "other"):
                await watch(thread, root, a, lambda: b, action, follow_selection=True)
            action.assert_not_awaited()


class ProbeSelection(unittest.IsolatedAsyncioTestCase):
    async def test_switch_during_probe_discards_old_contact_status(self):
        import uuid
        from unittest.mock import patch
        from codex_wake import watch

        selected = {"profile": "one", "identity": "@one:test",
                    "peer": "a", "contact": "@a:test"}
        discover = Mock(return_value=selected)

        async def change(profile, op, peer, mode):
            self.assertEqual((profile, op, peer, mode), ("one", "check", "a", "probe"))
            discover.return_value = {**selected, "peer": "b", "contact": "@b:test"}
            return {"pending": "$old", "notifications": "manual"}

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("codex_wake.aiohttp.UnixConnector"),
            patch("codex_wake.aiohttp.ClientSession") as client,
            patch("codex_wake.Codex", return_value=AsyncMock()),
            patch("builtins.print") as output,
        ):
            client.return_value.__aenter__.return_value = unittest.mock.MagicMock()
            with self.assertRaisesRegex(ValueError, "Directory selection changed"):
                await watch(str(uuid.uuid4()), Path(tmp), selected, discover, change, probe=True)
            output.assert_not_called()
