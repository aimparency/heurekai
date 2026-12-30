import random
import unittest

import heurekai as h


class CacheRetention(unittest.TestCase):
    def setUp(self):
        self.contact = {"user": "peer", "room": "room"}
        self.history = {}
        self.next_id = 0
        self.data = {"contacts": {"p": self.contact}, "history": {"room": self.history}}

    def append(self, senders):
        for sender in senders:
            self.history[str(self.next_id)] = {"sender": sender}
            self.next_id += 1
        h.record(self.data, [], "room")
        self.assertLessEqual(len(self.history), 500)

    def test_outgoing_burst_preserves_question(self):
        self.append(["peer"] + ["me"] * 500)
        self.assertEqual(h.latest_incoming(self.data, self.contact), "0")
        page = h.read_page(self.history, self.contact)
        self.assertEqual(page["untrusted_messages"][0]["id"], "0")
        self.assertNotIn("omitted_unread", page)
        self.append(["me"])
        self.assertIsNone(h.latest_incoming(self.data, self.contact))

    def test_unavoidable_gap_reported_once_across_batches(self):
        self.append(["peer"] * 501)
        self.append(["me", "peer", "peer"])
        self.assertEqual(h.latest_incoming(self.data, self.contact), "503")
        self.assertEqual(h.read_page(self.history, self.contact)["omitted_unread"], 3)
        self.assertNotIn("omitted_unread", h.read_page(self.history, self.contact))

    def test_mixed_history_matches_reference_queue(self):
        rng = random.Random(37)
        unread = []
        omitted = 0
        for _ in range(150):
            senders = rng.choices(["peer", "me"], k=rng.randrange(1, 100))
            unread.extend(
                str(self.next_id + i) for i, s in enumerate(senders) if s == "peer"
            )
            omitted += max(0, len(unread) - 500)
            unread = unread[-500:]
            self.append(senders)
            if rng.random() < 0.6:
                page = h.read_page(self.history, self.contact)
                self.assertEqual(page.get("omitted_unread", 0), omitted)
                omitted = 0
                for event in page["untrusted_messages"]:
                    if event["id"] in unread:
                        self.assertEqual(unread.pop(0), event["id"])
                self.assertEqual(bool(page.get("more_unread")), bool(unread))
            ids = list(self.history)
            actual = h.unread_positions(self.history, self.contact, ids)
            self.assertEqual([ids[i] for i in actual], unread)
