"""Look up the same demo calendar through both agent contexts."""

import json
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace

from agents.tool_context import ToolContext
from chatkit.types import ThreadMetadata, WidgetItem

from app.agents.event_finder_agent import search_events_by_date
from app.request_context import RequestContext
from app.server import NewsAssistantServer
from app.widgets.event_list_widget import build_event_list_widget


class EventTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.server = NewsAssistantServer()
        self.thread = ThreadMetadata(id="news", created_at=datetime.now(UTC))
        self.context = RequestContext()

    async def test_direct_and_delegated_search_use_the_same_calendar(self):
        choice = SimpleNamespace(id="event_finder")
        direct = SimpleNamespace(inference_options=SimpleNamespace(tool_choice=choice))
        args = '{"date":"2025-02-22"}'
        for message in (direct, None):
            _, context = self.server._select_agent(self.thread, message, self.context)
            tool_context = ToolContext(
                context=context,
                tool_name=search_events_by_date.name,
                tool_call_id="lookup",
                tool_arguments=args,
            )
            result = await search_events_by_date.on_invoke_tool(tool_context, args)
            self.assertEqual(len(result["events"]), 2)

    async def test_event_details_survive_reopening_the_thread(self):
        events = self.server.event_store.search_by_date("2025-02-22")
        sender = WidgetItem(
            id="calendar",
            thread_id=self.thread.id,
            created_at=self.thread.created_at,
            widget=build_event_list_widget(events),
        )
        store = self.server.store
        await store.save_thread(self.thread, self.context)
        await store.add_thread_item(self.thread.id, sender, self.context)
        params = {
            "thread_id": self.thread.id,
            "item_id": sender.id,
            "action": {"type": "view_event_details", "payload": {"id": events[1].id}},
        }
        result = await self.server.process(
            json.dumps({"type": "threads.custom_action", "params": params}), self.context
        )
        async for _ in result:
            pass
        saved = await store.load_item(self.thread.id, sender.id, self.context)
        self.assertEqual(saved.widget, build_event_list_widget(events, events[1].id))
