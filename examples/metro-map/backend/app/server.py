"""
MetroMapServer implements the ChatKitServer interface for the metro-map demo.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator

from chatkit.server import ChatKitServer
from chatkit.types import (
    Action,
    AssistantMessageContent,
    AssistantMessageItem,
    ClientEffectEvent,
    HiddenContextItem,
    ThreadItemDoneEvent,
    ThreadItemReplacedEvent,
    ThreadMetadata,
    ThreadStreamEvent,
    UserMessageItem,
    WidgetItem,
)
from chatkit_sample.store import MemoryStore
from chatkit_sample.stream import agent_stream

from .agents.metro_map_agent import MetroAgentContext, metro_map_agent
from .agents.title_agent import title_agent
from .data.metro_map_store import MetroMapStore
from .request_context import RequestContext
from .thread_item_converter import MetroMapThreadItemConverter, escape_field, escape_mentions
from .widgets.line_select_widget import build_line_select_widget


class MetroMapServer(ChatKitServer[RequestContext]):
    """ChatKit server wired up with the metro map assistant."""

    def __init__(self) -> None:
        self.store: MemoryStore = MemoryStore()
        super().__init__(self.store)

        data_dir = Path(__file__).resolve().parent / "data"
        self.metro_map_store = MetroMapStore(data_dir)
        self.thread_item_converter = MetroMapThreadItemConverter(self.metro_map_store)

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

        agent_context = MetroAgentContext(
            thread=thread,
            store=self.store,
            metro=self.metro_map_store,
            request_context=context,
        )

        async with agent_stream(
            metro_map_agent,
            input_items,
            agent_context,
            title_agent=title_agent,
            message=escape_mentions(input_user_message) if input_user_message else None,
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
        if action.type == "line.select":
            if not isinstance(action.payload, dict):
                return
            async for event in self._handle_line_select_action(
                thread, action.payload, sender, context
            ):
                yield event
            return

        return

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
                content=f"<LINE_SELECTED>{escape_field(line_id)}</LINE_SELECTED>",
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
