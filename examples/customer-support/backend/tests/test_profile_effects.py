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

    async def test_flight_search_streams_the_new_timeline_entry(self):
        server = CustomerSupportServer(agent_state=AirlineStateManager())
        context = SimpleNamespace(
            thread=SimpleNamespace(id="thread-a"),
            stream=AsyncMock(),
            stream_widget=AsyncMock(),
            generate_id=lambda _: "msg_search",
        )
        tool = next(tool for tool in server.agent.tools if tool.name == "flight_option_list")
        args = json.dumps(
            {
                "origin": "SFO",
                "destination": "LHR",
                "cabin": "economy",
                "depart_date": "2027-06-01",
                "return_date": "2027-06-08",
            }
        )
        await tool.on_invoke_tool(
            ToolContext(
                context=context, tool_name=tool.name, tool_call_id="search", tool_arguments=args
            ),
            args,
        )
        context.stream_widget.assert_awaited_once()
        (effect,) = [
            call.args[0]
            for call in context.stream.await_args_list
            if isinstance(call.args[0], ClientEffectEvent)
        ]
        self.assertEqual(effect, server._profile_effect("thread-a"))
        self.assertIn("SFO → LHR", effect.data["profile"]["timeline"][0]["entry"])
