"""
MetroMapServer implements the ChatKitServer interface for the metro-map demo.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator

from agents import ModelBehaviorError, Runner
from chatkit.agents import stream_agent_response
from chatkit.server import ChatKitServer
from chatkit.types import (
    Action,
    AssistantMessageContent,
    AssistantMessageItem,
    Attachment,
    ClientEffectEvent,
    HiddenContextItem,
    ThreadItemDoneEvent,
    ThreadItemReplacedEvent,
    ThreadMetadata,
    ThreadStreamEvent,
    UserMessageItem,
    WidgetItem,
)
from openai import APIError
from openai.types.responses import ResponseInputContentParam

from .agents.metro_map_agent import MetroAgentContext, metro_map_agent
from .agents.title_agent import title_agent
from .data.metro_map_store import MetroMapStore
from .memory_store import MemoryStore
from .request_context import RequestContext
from .thread_item_converter import MetroMapThreadItemConverter
from .widgets.line_select_widget import build_line_select_widget

logger = logging.getLogger(__name__)


class MetroMapServer(ChatKitServer[RequestContext]):
    """ChatKit server wired up with the metro map assistant."""

    def __init__(self) -> None:
        self.store: MemoryStore = MemoryStore()
        super().__init__(self.store)

        data_dir = Path(__file__).resolve().parent / "data"
        self.metro_map_store = MetroMapStore(data_dir)
        self.thread_item_converter = MetroMapThreadItemConverter(self.metro_map_store)
        self.title_agent = title_agent

    # -- Required overrides ----------------------------------------------------
    async def respond(
        self,
        thread: ThreadMetadata,
        input_user_message: UserMessageItem | None,
        context: RequestContext,
    ) -> AsyncIterator[ThreadStreamEvent]:
        updating_thread_title = asyncio.create_task(
            self._maybe_update_thread_title(thread, input_user_message, context)
        )

        items_page = await self.store.load_thread_items(
            thread.id,
            after=None,
            limit=20,
            order="desc",
            context=context,
        )
        items = list(reversed(items_page.data))

        input_items = await self.thread_item_converter.to_agent_input(items)

        agent_context = MetroAgentContext(
            thread=thread,
            store=self.store,
            metro=self.metro_map_store,
            request_context=context,
        )

        result = Runner.run_streamed(metro_map_agent, input_items, context=agent_context)

        async for event in stream_agent_response(agent_context, result):
            yield event
        await updating_thread_title

    async def action(
        self,
        thread: ThreadMetadata,
        action: Action[str, Any],
        sender: WidgetItem | None,
        context: RequestContext,
    ) -> AsyncIterator[ThreadStreamEvent]:
        if action.type == "line.select":
            if not isinstance(action.payload, dict):
                return
            async for event in self._handle_line_select_action(
                thread, action.payload, sender, context
            ):
                yield event
            return

        return

    async def to_message_content(self, _input: Attachment) -> ResponseInputContentParam:
        raise RuntimeError("File attachments are not supported in this demo.")

    # -- Helpers ----------------------------------------------------
    async def _handle_line_select_action(
        self,
        thread: ThreadMetadata,
        payload: dict[str, Any],
        sender: WidgetItem | None,
        context: RequestContext,
    ) -> AsyncIterator[ThreadStreamEvent]:
        line_id = payload.get("id")
        if not isinstance(line_id, str) or not self.metro_map_store.find_line(line_id):
            return
        if not sender or sender.thread_id != thread.id:
            return
        rows = sender.widget.model_dump().get("children") or []
        if not any(
            row.get("key") == line_id
            and (row.get("onClickAction") or {}).get("type") == "line.select"
            for row in rows
        ):
            return

        # Update the widget to show the selected line and disable further clicks.
        updated_widget = build_line_select_widget(
            self.metro_map_store.list_lines(),
            selected=line_id,
        )

        # Add hidden context so the agent can pick up the chosen line id on the next run.
        await self.store.add_thread_item(
            thread.id,
            HiddenContextItem(
                id=self.store.generate_item_id("message", thread, context),
                thread_id=thread.id,
                created_at=datetime.now(),
                content=f"<LINE_SELECTED>{line_id}</LINE_SELECTED>",
            ),
            context=context,
        )

        yield ThreadItemReplacedEvent(item=sender.model_copy(update={"widget": updated_widget}))
        yield ThreadItemDoneEvent(
            item=AssistantMessageItem(
                thread_id=thread.id,
                id=self.store.generate_item_id("message", thread, context),
                created_at=datetime.now(),
                content=[
                    AssistantMessageContent(
                        text="Would you like to add the station to the beginning or end of the line?"
                    )
                ],
            ),
        )

        yield ClientEffectEvent(
            name="location_select_mode",
            data={"threadId": thread.id, "lineId": line_id},
        )

    async def _maybe_update_thread_title(
        self,
        thread: ThreadMetadata,
        user_message: UserMessageItem | None,
        context: RequestContext,
    ) -> None:
        if user_message is None or thread.title is not None:
            return

        try:
            run = await Runner.run(
                self.title_agent,
                input=await self.thread_item_converter.to_agent_input(user_message),
            )
        except (APIError, ModelBehaviorError):
            logger.warning("Could not generate a conversation title")
            return

        # Bound titles even in languages without spaces and keep any concurrent rename.
        title = " ".join((run.final_output or "").split()[:5]).strip(" .!?。！？")
        title = (title[:1].upper() + title[1:])[:80].rstrip()
        if thread.title is not None or not any(char.isalnum() for char in title):
            return
        thread.title = title
        await self.store.save_thread(thread, context=context)


def create_chatkit_server() -> MetroMapServer | None:
    try:
        return MetroMapServer()
    except ImportError:
        return None
