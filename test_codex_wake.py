import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from codex_wake import Codex, EndWatch, NOTICE, tick


class Wake(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.marker = Path(tmp.name) / "event"
        self.codex = AsyncMock()
        self.codex.idle.return_value = True
        self.pending = AsyncMock(return_value="UNTRUSTED EVENT")
        self.validate = Mock()

    def poll(self):
        return tick(self.codex, "thread", self.pending, self.marker, self.validate)

    async def test_idle_only_once_per_event_and_no_peer_content(self):
        self.assertEqual(await self.poll(), "notified")
        self.assertEqual(await self.poll(), "already notified")
        self.codex.call.assert_awaited_once_with("turn/start", {
            "threadId": "thread",
            "input": [{"type": "text", "text": NOTICE, "text_elements": []}],
        })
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

    async def test_target_validation(self):
        codex = Codex(AsyncMock())
        thread = dict(id="id", cwd=str(Path.cwd()), status={"type": "idle"}, canAcceptDirectInput=True)
        codex.call = AsyncMock(return_value={"thread": thread})
        self.assertTrue(await codex.idle("id"))
        for change in (dict(id="other"), dict(cwd="/"), dict(status={"type":"notLoaded"}),
                       dict(canAcceptDirectInput=False)):
            codex.call.return_value = {"thread": {**thread, **change}}
            with self.assertRaises(EndWatch):
                await codex.idle("id")
