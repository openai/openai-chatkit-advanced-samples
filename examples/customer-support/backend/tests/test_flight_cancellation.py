"""Exercise the flight tool, stored confirmation card and ChatKit action offline."""

import json
import os
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from agents.tool_context import ToolContext
from chatkit.types import Action, ThreadMetadata, WidgetItem

from app.airline_state import AirlineStateManager
from app.flight_cancellation import CANCELLATION_ACTION, cancellation_card

with patch.dict(os.environ, {"OPENAI_API_KEY": "offline-test"}):
    from app.server import CustomerSupportServer, _profile_to_input_item


class CancellationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.state = AirlineStateManager()
        self.server = CustomerSupportServer(agent_state=self.state)
        self.thread = ThreadMetadata(id="first", created_at=datetime.now(UTC))
        self.profile = self.state.get_profile(self.thread.id)
        self.first, self.second = [
            self.state.record_flight_booking(
                self.thread.id, "OA917", date, "LHR", "CDG", "08:00", "10:00", seat="8A"
            )
            for date in ("2026-11-01", "2026-11-15")
        ]
        self.sender = WidgetItem(
            id="confirmation",
            thread_id=self.thread.id,
            created_at=datetime.now(UTC),
            widget=cancellation_card(self.second),
        )
        self.action = Action(
            type=CANCELLATION_ACTION,
            payload={"segment_id": self.second.segment_id, "choice": "cancel"},
        )

    async def click(self, action, sender):
        return [event async for event in self.server.action(self.thread, action, sender, {})]

    async def test_tool_only_prompts_and_identifies_the_requested_departure(self):
        tool = next(t for t in self.server.agent.tools if t.name == "request_flight_cancellation")
        context = SimpleNamespace(thread=self.thread, stream_widget=AsyncMock())
        args = json.dumps({"segment_id": self.second.segment_id})
        await tool.on_invoke_tool(
            ToolContext(
                context=context, tool_name=tool.name, tool_call_id="test", tool_arguments=args
            ),
            args,
        )
        context.stream_widget.assert_awaited_once_with(self.sender.widget)
        self.assertEqual(self.second.status, "Scheduled")
        profile_input = _profile_to_input_item(self.profile)
        self.assertIn(self.second.segment_id, profile_input["content"][0]["text"])
        self.assertNotEqual(self.first.segment_id, self.second.segment_id)
        prompt = self.sender.widget.model_dump()["children"][0]["value"]
        for detail in ("OA917", "LHR", "CDG", "2026-11-15", "08:00"):
            self.assertIn(detail, prompt)

    async def test_confirm_only_the_second_departure_and_persist_the_receipt(self):
        # Exercise the same serialized action and stored sender as the ChatKit endpoint.
        sender = WidgetItem.model_validate_json(self.sender.model_dump_json())
        await self.server.store.save_thread(self.thread, {})
        await self.server.store.add_thread_item(self.thread.id, sender, {})
        action = self.sender.widget.model_dump()["confirm"]["action"]
        request = json.dumps(
            {
                "type": "threads.custom_action",
                "params": {"thread_id": self.thread.id, "item_id": sender.id, "action": action},
            }
        )
        result = await self.server.process(request, {})
        events = b"".join([chunk async for chunk in result])
        self.assertIn(b"customer_profile/update", events)
        self.assertEqual(self.second.status, "Cancelled")
        self.assertTrue(
            all(s.status == "Scheduled" for s in self.profile.segments if s != self.second)
        )
        self.assertIn("2026-11-15", self.profile.timeline[0]["entry"])
        receipt = await self.server.store.load_item(self.thread.id, sender.id, {})
        self.assertIn("Cancelled OA917", receipt.copy_text)
        self.assertNotIn("refund", receipt.copy_text.lower())
        self.assertNotIn("confirm", receipt.widget.model_dump(exclude_none=True))

    async def test_keep_then_replay_does_not_cancel(self):
        keep = self.sender.widget.model_dump()["cancel"]["action"]
        events = await self.click(Action.model_validate(keep), self.sender)
        self.assertIn("Kept OA917", events[0].item.copy_text)
        self.assertEqual(await self.click(self.action, self.sender), [])
        self.assertEqual(self.second.status, "Scheduled")

    async def test_interrupted_confirmation_is_applied_once(self):
        before = len(self.profile.timeline)
        stream = self.server.action(self.thread, self.action, self.sender, {})
        await anext(stream)
        await stream.aclose()
        self.assertEqual(await self.click(self.action, self.sender), [])
        self.assertEqual(len(self.profile.timeline), before + 1)
        self.assertEqual(self.second.status, "Cancelled")

    async def test_missing_sender_other_thread_and_invalid_ids_are_rejected(self):
        before = self.profile.to_dict()
        for sender in (None, self.sender.model_copy(update={"thread_id": "other"})):
            self.assertEqual(await self.click(self.action, sender), [])
        foreign_id = self.state.get_profile("other").segments[0].segment_id
        for target in ("missing", foreign_id, self.first.segment_id, "OA917"):
            action = Action(
                type=CANCELLATION_ACTION, payload={"segment_id": target, "choice": "cancel"}
            )
            await self.click(action, self.sender)
        self.assertEqual(self.profile.to_dict(), before)

    async def test_changed_departure_requires_new_confirmation(self):
        self.second.departure_time = "11:30"
        await self.click(self.action, self.sender)
        self.assertEqual(self.second.status, "Scheduled")

    async def test_seat_change_targets_one_scheduled_departure(self):
        self.state.change_seat(self.thread.id, self.second.segment_id, " 14c ")
        self.assertEqual((self.first.seat, self.second.seat), ("8A", "14C"))
        self.state.cancel_segment(self.thread.id, self.second.segment_id)
        before = self.profile.to_dict()
        for invalid in ("OA917", self.second.segment_id):
            with self.assertRaises(ValueError):
                self.state.change_seat(self.thread.id, invalid, "5D")
        self.assertEqual(self.profile.to_dict(), before)
