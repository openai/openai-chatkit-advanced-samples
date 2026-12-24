"""Every profile update must identify its source thread, including tool results."""

import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from agents.tool_context import ToolContext
from chatkit.types import ClientEffectEvent

with patch.dict(os.environ, {"OPENAI_API_KEY": "offline-test"}):
    from app.airline_state import AirlineStateManager
    from app.server import CustomerSupportServer, _profile_to_input_item


class ProfileEffectTests(unittest.IsolatedAsyncioTestCase):
    def test_starter_prompts_have_the_same_facts_as_the_panel(self):
        state = AirlineStateManager()
        profile = state.get_profile("a")
        state.mark_widget_consumed("a", "internal-widget")
        panel = state.to_dict("a")
        text = _profile_to_input_item(profile)["content"][0]["text"]
        for fact in (
            profile.loyalty_progress.next_tier,
            str(profile.loyalty_progress.points_earned),
            profile.loyalty_progress.renewal_date,
            *profile.spotlight,
            *profile.tier_benefits,
        ):
            self.assertIn(fact, text)
        self.assertIn(panel["scenario_date"], text)
        self.assertLess(panel["scenario_date"], profile.segments[0].date)
        self.assertNotIn("internal-widget", text)
        self.assertNotIn("booked_widget_ids", panel)

    async def test_tool_and_widget_updates_include_the_source_thread(self):
        server = CustomerSupportServer(agent_state=AirlineStateManager())
        context = SimpleNamespace(thread=SimpleNamespace(id="thread-a"), stream=AsyncMock())
        tool = next(tool for tool in server.agent.tools if tool.name == "add_checked_bag")
        await tool.on_invoke_tool(
            ToolContext(
                context=context, tool_name=tool.name, tool_call_id="bag", tool_arguments="{}"
            ),
            "{}",
        )
        context.stream.assert_awaited_once()
        for effect in (context.stream.await_args.args[0], server._profile_effect("thread-a")):
            self.assertEqual(effect.name, "customer_profile/update")
            self.assertEqual(effect.data["threadId"], "thread-a")
            self.assertEqual(effect.data["profile"]["bags_checked"], 1)

    async def search_flights(self, **overrides):
        server = CustomerSupportServer(agent_state=AirlineStateManager())
        context = SimpleNamespace(
            thread=SimpleNamespace(id="thread-a"),
            stream=AsyncMock(),
            stream_widget=AsyncMock(),
            generate_id=lambda _: "msg_search",
        )
        before = server.agent_state.to_dict("thread-a")
        tool = next(tool for tool in server.agent.tools if tool.name == "flight_option_list")
        args = json.dumps(
            {
                "origin": " sfo ",
                "destination": "lhr",
                "cabin": "economy",
                "depart_date": "2027-06-01",
                "return_date": "2027-06-08",
                **overrides,
            }
        )
        await tool.on_invoke_tool(
            ToolContext(
                context=context, tool_name=tool.name, tool_call_id="search", tool_arguments=args
            ),
            args,
        )
        return server, context, before

    async def test_invalid_search_asks_for_correction_before_logging_or_showing_options(self):
        for invalid in (
            {"origin": "San Francisco"},
            {"destination": "Tokyo"},
            {"destination": "SFO"},
            {"destination": "J4K"},
            {"depart_date": "2027-02-29"},
            {"return_date": "June 8"},
            {"return_date": "20270608"},
            {"return_date": "2027-05-31"},
        ):
            with self.subTest(invalid=invalid):
                server, context, before = await self.search_flights(**invalid)
                context.stream_widget.assert_not_awaited()
                context.stream.assert_awaited_once()
                message = context.stream.await_args.args[0].item
                self.assertTrue(message.content[0].text)
                self.assertEqual(server.agent_state.to_dict("thread-a"), before)

    async def test_flight_search_streams_the_new_timeline_entry(self):
        server, context, _ = await self.search_flights()
        context.stream_widget.assert_awaited_once()
        (effect,) = [
            call.args[0]
            for call in context.stream.await_args_list
            if isinstance(call.args[0], ClientEffectEvent)
        ]
        self.assertEqual(effect, server._profile_effect("thread-a"))
        self.assertIn("SFO → LHR", effect.data["profile"]["timeline"][0]["entry"])
