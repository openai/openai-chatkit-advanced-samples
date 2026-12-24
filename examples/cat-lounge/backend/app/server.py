"""
CatAssistantServer implements the ChatKitServer interface.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, AsyncIterator

from chatkit.agents import ResponseStreamConverter
from chatkit.server import ChatKitServer
from chatkit.types import (
    Action,
    AssistantMessageContent,
    AssistantMessageItem,
    StreamOptions,
    ThreadItemDoneEvent,
    ThreadItemReplacedEvent,
    ThreadMetadata,
    ThreadStreamEvent,
    UserMessageItem,
    WidgetItem,
)
from chatkit_sample.store import MemoryStore
from chatkit_sample.stream import agent_stream

from .cat_agent import CatAgentContext, cat_agent, cat_status_event, save_cat_name
from .cat_store import CatStore
from .thread_item_converter import BasicThreadItemConverter
from .widgets.name_suggestions_widget import (
    CatNameSelectionPayload,
    build_name_suggestions_widget,
)


class CatAssistantServer(ChatKitServer[dict[str, Any]]):
    """ChatKit server wired up with the virtual cat caretaker."""

    def __init__(self) -> None:
        self.store: MemoryStore = MemoryStore()
        super().__init__(self.store)

        self.cat_store = CatStore()
        self.store.on_delete = self.cat_store.delete
        self.thread_item_converter = BasicThreadItemConverter()

    # -- Required overrides ----------------------------------------------------
    async def action(
        self,
        thread: ThreadMetadata,
        action: Action[str, Any],
        sender: WidgetItem | None,
        context: dict[str, Any],
    ) -> AsyncIterator[ThreadStreamEvent]:
        if action.type == "cats.select_name":
            async for event in self._handle_select_name_action(
                thread,
                action.payload,
                sender,
                context,
            ):
                yield event
            return

        return

    async def respond(
        self,
        thread: ThreadMetadata,
        input_user_message: UserMessageItem | None,
        context: dict[str, Any],
    ) -> AsyncIterator[ThreadStreamEvent]:
        # The agent context includes information that we'll be able to access in tool calls.
        # This is NOT sent to the model as input.
        agent_context = CatAgentContext(
            thread=thread,
            store=self.store,
            cats=self.cat_store,
            request_context=context,
        )

        # Give the agent the most recent 20 items, including hidden care updates.
        items_page = await self.store.load_thread_items(
            thread.id,
            after=None,
            limit=20,
            order="desc",
            context=context,
        )

        # Runner expects the most recent message to be last.
        items = list(reversed(items_page.data))

        # Translate ChatKit thread items into agent input.
        input_items = await self.thread_item_converter.to_agent_input(items)

        async with agent_stream(
            cat_agent,
            input_items,
            agent_context,
            converter=ResponseStreamConverter(partial_images=3),
        ) as events:
            async for event in events:
                yield event

    def get_stream_options(self, thread: ThreadMetadata, context: dict[str, Any]) -> StreamOptions:
        # Don't allow stream cancellation because most cat-lounge interactions update the cat's state.
        return StreamOptions(allow_cancel=False)

    # -- Helpers ----------------------------------------------------
    async def _handle_select_name_action(
        self,
        thread: ThreadMetadata,
        payload: dict[str, Any],
        sender: WidgetItem | None,
        context: dict[str, Any],
    ) -> AsyncIterator[ThreadStreamEvent]:
        if not sender or sender.thread_id != thread.id or not isinstance(payload, dict):
            return
        # Read the suggestions from the saved card, including their original descriptions.
        for row in sender.widget.model_dump().get("children") or []:
            click = row.get("onClickAction") or {}
            if click.get("type") == "cats.select_name" and row.get("key") == payload.get("name"):
                choice = CatNameSelectionPayload.model_validate(click["payload"])
                break
        else:
            return

        agent_context = CatAgentContext(
            thread=thread, store=self.store, cats=self.cat_store, request_context=context
        )
        try:
            state, chosen = await save_cat_name(agent_context, choice.name)
        except ValueError:
            return

        # The name and title must be saved even if the client stops after this event.
        widget = build_name_suggestions_widget(choice.options, selected=state.name)
        yield ThreadItemReplacedEvent(item=sender.model_copy(update={"widget": widget}))
        if chosen:
            yield cat_status_event(thread.id, state, f"Now called {state.name}")
            message = f"{state.name}’s profile card is ready. Would you like to see it?"
        else:
            message = f"{state.name} already has a name, so we can’t rename them."

        yield ThreadItemDoneEvent(
            item=AssistantMessageItem(
                id=agent_context.generate_id("message"),
                thread_id=thread.id,
                created_at=datetime.now(),
                content=[AssistantMessageContent(text=message)],
            )
        )
