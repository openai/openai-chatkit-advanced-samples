"""Every profile update must identify its source thread, including tool results."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from agents.tool_context import ToolContext

with patch.dict(os.environ, {"OPENAI_API_KEY": "offline-test"}):
    from app.airline_state import AirlineStateManager
    from app.server import CustomerSupportServer


class ProfileEffectTests(unittest.IsolatedAsyncioTestCase):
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
