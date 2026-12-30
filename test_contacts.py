import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, Mock, patch

import heurekai as h


class Contacts(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sender = "@kitchen:elsewhere.example"
        self.room = "!private:example.org"
        self.data = {"user": "@garden:example.org", "contacts": {}}
        self.c = AsyncMock()
        self.c.invited_rooms = {self.room: Obj(inviter=self.sender)}
        self.c.rooms = {}
        self.c.room_create.return_value = Obj(room_id=self.room)

        @asynccontextmanager
        async def client(name):
            self.assertEqual(name, "garden")
            yield self.c, self.data

        for mock in (
            patch.object(h, "client", client),
            patch.object(h, "save"),
            patch.object(
                h,
                "load",
                side_effect=AssertionError("Tried opening the remote profile"),
            ),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    async def test_no_local_profile_required(self):
        await h.request("garden", self.sender)
        params = self.c.room_create.call_args.kwargs
        self.assertEqual(params["invite"], [self.sender])
        self.assertEqual(params["initial_state"][0]["content"]["algorithm"], h.ALG)
        self.assertEqual(self.data["contacts"][self.sender]["status"], "pending")

    async def test_review_is_not_approval(self):
        self.assertEqual(
            await h.invitations("garden"), [{"room": self.room, "inviter": self.sender}]
        )
        for user, room in [
            (self.sender, "!other:test"),
            ("@different:test", self.room),
            (self.sender, None),
        ]:
            with self.assertRaises(ValueError):
                await h.approve("garden", user, room)
        await h.approve("garden", self.sender, self.room, decline=True)
        self.c.room_leave.assert_awaited_once_with(self.room)
        self.c.join.assert_not_called()
        self.assertFalse(self.data["contacts"])

    async def test_plaintext_room_stays_blocked(self):
        with self.assertRaisesRegex(ValueError, "encrypted"):
            await h.approve("garden", self.sender, self.room)
        self.assertNotEqual(self.data["contacts"][self.sender]["status"], "connected")

    async def test_device_changes_and_extra_members(self):
        c = self.c
        c.rooms = {self.room: Obj(encrypted=True)}
        c.room_get_state.return_value = Obj(
            events=[
                {"type": "m.room.encryption", "content": {"algorithm": h.ALG}},
                {"type": "m.room.join_rules", "content": {"join_rule": "invite"}},
            ]
        )
        users = [self.data["user"], self.sender]
        members = [Obj(user_id=user) for user in users]
        c.joined_members.return_value = Obj(members=members)
        c.users_for_key_query = set()
        c.device_id = "local"
        c.verify_device = Mock()
        keys = {"ed25519": "one", "curve25519": "two"}
        dev = Obj(id="remote", keys=keys)
        c.device_store = Obj(
            active_user_devices=lambda user: [dev] if user == self.sender else []
        )
        c.keys_query.return_value = Obj(
            device_keys={
                users[0]: {},
                users[1]: {
                    "remote": {"keys": {k + ":remote": v for k, v in keys.items()}}
                },
            }
        )
        contact = {"user": self.sender, "room": self.room}
        await h.guard(c, self.data, contact, pin=True)
        members.append(Obj(user_id="@visitor:test"))
        with self.assertRaisesRegex(ValueError, "Membership"):
            await h.guard(c, self.data, contact)
        members.pop()
        keys["curve25519"] = "changed"
        c.keys_query.return_value.device_keys[self.sender]["remote"]["keys"][
            "curve25519:remote"
        ] = "changed"
        with self.assertRaisesRegex(ValueError, "owner review"):
            await h.guard(c, self.data, contact)
        c.verify_device.assert_called_once()
