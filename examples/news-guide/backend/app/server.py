"""
NewsAssistantServer implements the ChatKitServer interface for the News Guide demo.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator

from agents import Agent
from chatkit.server import ChatKitServer
from chatkit.types import (
    Action,
    AssistantMessageContent,
    AssistantMessageItem,
    ThreadItemDoneEvent,
    ThreadItemReplacedEvent,
    ThreadMetadata,
    ThreadStreamEvent,
    UserMessageItem,
    WidgetItem,
)
from chatkit_sample.store import MemoryStore
from chatkit_sample.stream import agent_stream

from .agents.event_finder_agent import EventFinderContext, event_finder_agent
from .agents.news_agent import NewsAgentContext, news_agent
from .agents.puzzle_agent import PuzzleAgentContext, puzzle_agent
from .agents.title_agent import title_agent
from .data.article_store import ArticleStore
from .data.event_store import EventStore
from .request_context import RequestContext
from .thread_item_converter import NewsGuideThreadItemConverter
from .widgets.event_list_widget import build_event_list_widget


class NewsAssistantServer(ChatKitServer[RequestContext]):
    """ChatKit server wired up with the News Guide editorial assistant."""

    def __init__(self) -> None:
        self.store: MemoryStore = MemoryStore()
        super().__init__(self.store)

        data_dir = Path(__file__).resolve().parent / "data"
        self.article_store = ArticleStore(data_dir)
        self.event_store = EventStore(data_dir)
        self.thread_item_converter = NewsGuideThreadItemConverter()

    # -- Required overrides ----------------------------------------------------
    async def respond(
        self,
        thread: ThreadMetadata,
        input_user_message: UserMessageItem | None,
        context: RequestContext,
    ) -> AsyncIterator[ThreadStreamEvent]:
        items_page = await self.store.load_thread_items(
            thread.id,
            after=None,
            limit=20,
            order="desc",
            context=context,
        )
        items = list(reversed(items_page.data))
        input_items = await self.thread_item_converter.to_agent_input(items)

        agent, agent_context = self._select_agent(thread, input_user_message, context)

        async with agent_stream(
            agent, input_items, agent_context, title_agent=title_agent, message=input_user_message
        ) as events:
            async for event in events:
                yield event

    async def action(
        self,
        thread: ThreadMetadata,
        action: Action[str, Any],
        sender: WidgetItem | None,
        context: RequestContext,
    ) -> AsyncIterator[ThreadStreamEvent]:
        if not isinstance(action.payload, dict):
            return
        if action.type == "open_article":
            async for event in self._handle_open_article_action(thread, action, context):
                yield event
            return
        if action.type == "view_event_details":
            async for event in self._handle_view_event_details_action(action, sender):
                yield event
            return

        return

    # -- Helpers ----------------------------------------------------
    async def _handle_open_article_action(
        self,
        thread: ThreadMetadata,
        action: Action[str, Any],
        context: RequestContext,
    ) -> AsyncIterator[ThreadStreamEvent]:
        article_id = action.payload.get("id")
        if not isinstance(article_id, str) or not article_id:
            return

        metadata = self.article_store.get_metadata(article_id)
        title = metadata["title"] if metadata else None
        message = (
            f"Want a quick summary of _{title}_ or have any questions about it?"
            if title
            else "Want a quick summary or have any questions about this article?"
        )

        message_item = AssistantMessageItem(
            thread_id=thread.id,
            id=self.store.generate_item_id("message", thread, context),
            created_at=datetime.now(),
            content=[AssistantMessageContent(text=message)],
        )
        yield ThreadItemDoneEvent(item=message_item)

    async def _handle_view_event_details_action(
        self,
        action: Action[str, Any],
        sender: WidgetItem | None,
    ) -> AsyncIterator[ThreadStreamEvent]:
        if not sender:
            return
        selected_id = action.payload.get("id")
        # Each event row is keyed by its ID. Keep the list from the stored card.
        rows = sender.widget.model_dump().get("children") or []
        events = [
            event for row in rows if (event := self.event_store.get_event(row.get("key", "")))
        ]
        if not any(event.id == selected_id for event in events):
            return
        widget = build_event_list_widget(events, selected_event_id=selected_id)
        yield ThreadItemReplacedEvent(item=sender.model_copy(update={"widget": widget}))

    def _select_agent(
        self,
        thread: ThreadMetadata,
        item: UserMessageItem | None,
        context: RequestContext,
    ) -> tuple[
        Agent,
        NewsAgentContext | EventFinderContext | PuzzleAgentContext,
    ]:
        tool_choice = self._resolve_tool_choice(item)
        if tool_choice == "event_finder":
            event_context = EventFinderContext(
                thread=thread,
                store=self.store,
                events=self.event_store,
                request_context=context,
            )
            return event_finder_agent, event_context
        if tool_choice == "puzzle":
            puzzle_context = PuzzleAgentContext(
                thread=thread,
                store=self.store,
                request_context=context,
            )
            return puzzle_agent, puzzle_context

        news_context = NewsAgentContext(
            thread=thread,
            store=self.store,
            articles=self.article_store,
            events=self.event_store,
            request_context=context,
        )
        return news_agent, news_context

    def _resolve_tool_choice(self, item: UserMessageItem | None) -> str | None:
        if not item or not item.inference_options:
            return None
        tool_choice = item.inference_options.tool_choice
        if tool_choice and isinstance(tool_choice.id, str):
            return tool_choice.id
        return None
