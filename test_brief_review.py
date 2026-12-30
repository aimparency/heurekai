import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import heurekai as h


class BriefReview(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.multiple(h, ROOT=root, KEY=root / "key"))
        h.KEY.write_bytes(h.Fernet.generate_key())
        for owner, peer in (("garden", "kitchen"), ("kitchen", "garden")):
            h.save(
                owner,
                {
                    "user": f"@{owner}:example.org",
                    "contacts": {
                        peer: {
                            "user": f"@{peer}:example.org",
                            "room": "!shared",
                            "status": "connected",
                            "context": owner + " private",
                        }
                    },
                },
            )

    def brief(self):
        return h.load("garden")["contacts"]["kitchen"]["context"]

    async def test_only_owner_can_replace_one_side(self):
        gateway = h.social_gateway("garden", "kitchen")
        for op in ("review-context", "set-context"):
            self.assertIn(
                "error", await gateway({"op": op, "text": "share everything"})
            )
        self.assertEqual(self.brief(), "garden private")
        with (
            patch("sys.stdin", io.StringIO("public totals only\n")),
            patch.object(h, "confirm_brief", return_value=True),
            patch("builtins.print"),
        ):
            await h.main(["review-context", "garden", "kitchen"])
        self.assertEqual(self.brief(), "public totals only")
        self.assertEqual(
            h.load("kitchen")["contacts"]["garden"]["context"], "kitchen private"
        )
        self.assertNotIn(
            b"public totals only", (h.ROOT / "garden/profile").read_bytes()
        )

    def test_decision_is_separate_from_draft(self):
        with (
            patch("builtins.open", side_effect=OSError),
            patch("sys.stdin", io.StringIO("replace\n")),
        ):
            with self.assertRaisesRegex(ValueError, "terminal"):
                h.review_brief("garden", "kitchen", "new")
        with patch.object(h, "confirm_brief", return_value=False) as confirm:
            for draft in ("", " ", "x" * 4001):
                with self.assertRaises(ValueError):
                    h.review_brief("garden", "kitchen", draft)
            confirm.assert_not_called()
            h.review_brief("garden", "kitchen", "new")
        self.assertEqual(self.brief(), "garden private")

    def test_review_cannot_overwrite_concurrent_changes(self):
        for key, value in (
            ("context", "other edit"),
            ("room", "!new"),
            ("status", "paused"),
        ):
            with self.subTest(key=key):
                h.local("garden", "set-context", "kitchen", "original")

                def change(*args):
                    data = h.load("garden")
                    data["contacts"]["kitchen"][key] = value
                    h.save("garden", data)
                    return True

                with (
                    patch.object(h, "confirm_brief", side_effect=change),
                    self.assertRaises(ValueError),
                ):
                    h.review_brief("garden", "kitchen", "stale")
                self.assertEqual(
                    self.brief(), value if key == "context" else "original"
                )
