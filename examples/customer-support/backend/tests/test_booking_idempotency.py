"""Offline regressions for streamed flight selections.

Run from this backend directory with:
    python -m unittest discover -s tests -p 'test_booking_idempotency.py'
"""

from __future__ import annotations

import json
import os
import unittest
from datetime import UTC, datetime
from unittest.mock import patch

# Construct the sample's client without reading credentials or making API calls.
with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-test-key"}):
    from chatkit.types import (
        Action,
        AssistantMessageItem,
        ThreadItemDoneEvent,
        ThreadMetadata,
        WidgetItem,
    )

    from app.airline_state import AirlineStateManager
    from app.flight_options import (
        FlightSearchRequest,
        build_flight_options_widget,
        generate_flight_options,
    )
    from app.server import CustomerSupportServer


class BookingIdempotencyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.state = AirlineStateManager()
        self.server = CustomerSupportServer(agent_state=self.state, agent=object())
        self.thread = ThreadMetadata(
            id="synthetic-thread", created_at=datetime(2026, 1, 1, tzinfo=UTC)
        )
        request = FlightSearchRequest(
            origin="LHR",
            destination="CDG",
            depart_date="2026-11-01",
            return_date="2026-11-08",
            cabin="economy",
        )
        options = generate_flight_options(request)
        self.sender = WidgetItem(
            id="synthetic-widget",
            thread_id=self.thread.id,
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
            widget=build_flight_options_widget(options, request),
        )
        self.request = request
        self.action = self.choice(self.sender)
        self.original_count = len(self.state.get_profile(self.thread.id).segments)

    @staticmethod
    def choice(sender, index=0):
        click = sender.widget.model_dump()["children"][index]["onClickAction"]
        return Action(type=click["type"], payload=click["payload"])

    def selection(self, sender=None, action=None):
        return self.server.action(self.thread, action or self.action, sender or self.sender, {})

    async def return_card(self, sender=None, outbound_index=0):
        sender = sender or self.sender
        action = self.choice(sender, outbound_index)
        events = [event async for event in self.selection(sender, action)]
        (card,) = [
            e.item
            for e in events
            if isinstance(e, ThreadItemDoneEvent) and isinstance(e.item, WidgetItem)
        ]
        return card

    async def test_retry_while_first_confirmation_is_paused_does_not_book_twice(self):
        first = self.selection()
        try:
            await anext(first)
            self.assertEqual(
                len(self.state.get_profile(self.thread.id).segments), self.original_count + 1
            )
            repeated = [event async for event in self.selection()]
            self.assertEqual(repeated, [])
            self.assertEqual(
                len(self.state.get_profile(self.thread.id).segments), self.original_count + 1
            )
        finally:
            await first.aclose()

    async def test_retry_after_response_disconnect_does_not_book_twice(self):
        for leg in ("outbound", "return"):
            for count in (1, 2):
                with self.subTest(leg=leg, emitted_events=count):
                    sender = self.sender.model_copy(update={"id": f"widget-{leg}-{count}"})
                    widget = build_flight_options_widget(
                        generate_flight_options(self.request), self.request, leg=leg
                    )
                    sender = sender.model_copy(update={"widget": widget})
                    action = self.choice(sender)
                    before = len(self.state.get_profile(self.thread.id).segments)
                    first = self.selection(sender=sender, action=action)
                    try:
                        for _ in range(count):
                            await anext(first)
                    finally:
                        await first.aclose()
                    self.assertEqual(
                        [event async for event in self.selection(sender=sender, action=action)], []
                    )
                    self.assertEqual(
                        len(self.state.get_profile(self.thread.id).segments), before + 1
                    )

    async def test_completed_selection_remains_idempotent(self):
        events = [event async for event in self.selection()]
        self.assertIn(self.server._profile_effect(self.thread.id), events)
        self.assertEqual([event async for event in self.selection()], [])
        self.assertEqual(
            len(self.state.get_profile(self.thread.id).segments), self.original_count + 1
        )

    async def test_invalid_option_does_not_consume_widget(self):
        invalid = self.action.model_copy(
            update={"payload": {**self.action.payload, "id": "missing"}}
        )
        self.assertEqual([event async for event in self.selection(action=invalid)], [])
        self.assertFalse(self.state.is_widget_consumed(self.thread.id, self.sender.id))
        self.assertTrue([event async for event in self.selection()])
        self.assertEqual(
            len(self.state.get_profile(self.thread.id).segments), self.original_count + 1
        )

    async def test_other_widget_can_make_an_independent_booking(self):
        self.assertTrue([event async for event in self.selection()])
        other = self.sender.model_copy(update={"id": "other-widget"})
        self.assertTrue([event async for event in self.selection(sender=other)])
        self.assertEqual(
            len(self.state.get_profile(self.thread.id).segments), self.original_count + 2
        )

    async def test_only_a_choice_from_the_saved_card_can_book(self):
        await self.server.store.save_thread(self.thread, {})
        sender = WidgetItem.model_validate_json(self.sender.model_dump_json())
        await self.server.store.add_thread_item(self.thread.id, sender, {})

        async def click(payload, item_id=None):
            params = {
                "thread_id": self.thread.id,
                "item_id": item_id,
                "action": {"type": "flight.select", "payload": payload},
            }
            result = await self.server.process(
                json.dumps({"type": "threads.custom_action", "params": params}), {}
            )
            return b"".join([chunk async for chunk in result])

        before = self.state.to_dict(self.thread.id)
        payload = self.action.payload
        await click(payload)
        await click({**payload, "leg": "return"}, sender.id)
        await click({**payload, "request": {**payload["request"], "destination": "JFK"}}, sender.id)
        self.assertEqual(self.state.to_dict(self.thread.id), before)
        self.assertIn(b"customer_profile/update", await click(payload, sender.id))
        receipt = await self.server.store.load_item(self.thread.id, sender.id, {})
        self.assertIsNone(receipt.widget.model_dump()["children"][0].get("onClickAction"))
        await click(payload, sender.id)
        self.assertEqual(
            len(self.state.get_profile(self.thread.id).segments), self.original_count + 1
        )

    async def test_return_picker_respects_outbound_arrival(self):
        for return_date, departures, returns in (
            ("2026-11-01", ["08:10", "12:35"], ["21:55"]),
            ("2026-11-02", ["08:10", "12:35", "21:55"], ["08:10", "12:35", "21:55"]),
        ):
            request = self.request.model_copy(update={"return_date": return_date})
            self.assertIsNone(request.search_error())
            options = generate_flight_options(request)
            self.assertEqual([option.dep_time for option in options], departures)
            widget = build_flight_options_widget(options, request)
            for index, option in enumerate(options):
                with self.subTest(date=return_date, outbound=option.id):
                    sender = self.sender.model_copy(
                        update={"id": f"{return_date}-{option.id}", "widget": widget}
                    )
                    card = await self.return_card(sender, index)
                    choices = self.choice(card).payload["options"]
                    self.assertEqual([option["dep_time"] for option in choices], returns)

    async def test_same_day_return_requires_departure_after_selected_arrival(self):
        request = self.request.model_copy(update={"return_date": self.request.depart_date})
        # Move the morning arrival across the 12:35 cutoff without changing the midday flight.
        for morning_arrival, outbound_index, expected in (
            ("12:34", 0, ["12:35", "21:55"]),
            ("12:34", 1, ["21:55"]),
            ("12:35", 0, ["21:55"]),
        ):
            with self.subTest(morning_arrival=morning_arrival, outbound=outbound_index):
                options = generate_flight_options(request)
                options[0].arr_time = morning_arrival
                widget = build_flight_options_widget(options, request)
                sender = self.sender.model_copy(
                    update={"id": f"{morning_arrival}-{outbound_index}", "widget": widget}
                )
                card = await self.return_card(sender, outbound_index)
                choice = self.choice(card)
                choices = choice.payload["options"]
                self.assertEqual([option["dep_time"] for option in choices], expected)
                self.assertEqual(choice.payload["leg"], "return")
                rows = card.widget.model_dump()["children"]
                self.assertEqual(
                    [row["onClickAction"]["payload"]["id"] for row in rows],
                    [option["id"] for option in choices],
                )

                segments = self.state.get_profile(self.thread.id).segments
                before = len(segments)
                reply = [event async for event in self.selection(card, choice)]
                self.assertIn(self.server._profile_effect(self.thread.id), reply)
                self.assertEqual(len(segments), before + 1)
                booked = segments[-1]
                self.assertEqual(
                    (booked.origin, booked.destination, booked.date, booked.departure_time),
                    (request.destination, request.origin, request.return_date, expected[0]),
                )

    async def test_return_receipt_only_describes_the_return_leg(self):
        card = await self.return_card()
        reply = [e async for e in self.selection(card, self.choice(card))]
        receipt = next(
            e.item.content[0].text
            for e in reply
            if isinstance(e, ThreadItemDoneEvent) and isinstance(e.item, AssistantMessageItem)
        )
        self.assertNotIn(self.request.depart_date, receipt)
        booked = self.state.get_profile(self.thread.id).segments[-1]
        self.assertEqual(
            (booked.origin, booked.destination, booked.date), ("CDG", "LHR", "2026-11-08")
        )
        self.assertNotIn("hold", str(self.state.get_profile(self.thread.id).timeline))


if __name__ == "__main__":
    unittest.main()
