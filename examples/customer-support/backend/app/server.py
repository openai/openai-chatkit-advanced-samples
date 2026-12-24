"""ChatKit server wiring for the customer-support experience."""

from __future__ import annotations

import asyncio
import io
import logging
import random
from datetime import datetime
from typing import Any, AsyncIterator, Callable

from agents import ModelBehaviorError, Runner
from chatkit.agents import AgentContext, stream_agent_response
from chatkit.server import ChatKitServer
from chatkit.types import (
    Action,
    AssistantMessageContent,
    AssistantMessageItem,
    AudioInput,
    ClientEffectEvent,
    ThreadItemDoneEvent,
    ThreadItemReplacedEvent,
    ThreadMetadata,
    ThreadStreamEvent,
    TranscriptionResult,
    UserMessageItem,
    WidgetItem,
)
from fastapi import HTTPException
from openai import APIError, AsyncOpenAI
from openai.types.responses import (
    EasyInputMessageParam,
    ResponseInputTextParam,
)

from .airline_state import AirlineStateManager, CustomerProfile
from .attachment_store import LocalAttachmentStore
from .flight_cancellation import (
    CANCELLATION_ACTION,
    CancellationDecision,
    cancellation_card,
)
from .flight_options import (
    FLIGHT_SELECT_ACTION_TYPE,
    FlightSearchRequest,
    FlightSelectPayload,
    build_flight_options_widget,
    generate_flight_options,
)
from .meal_preferences import (
    SET_MEAL_PREFERENCE_ACTION_TYPE,
    SetMealPreferencePayload,
    build_meal_preference_widget,
    meal_preference_label,
)
from .memory_store import MemoryStore
from .support_agent import build_support_agent, state_manager, support_agent
from .thread_item_converter import CustomerSupportThreadItemConverter
from .title_agent import title_agent

logger = logging.getLogger(__name__)

client = AsyncOpenAI()

ActionHandler = Callable[
    [ThreadMetadata, Action[str, Any], WidgetItem, dict[str, Any]],
    AsyncIterator[ThreadStreamEvent],
]


def _offered_on_list(sender: WidgetItem, action: Action[str, Any]) -> bool:
    """Check the flight or meal choice against the saved list."""
    for row in sender.widget.model_dump().get("children") or []:
        click = row.get("onClickAction") or {}
        if click.get("type") == action.type and click.get("payload") == action.payload:
            return True
    return False


def _profile_to_input_item(profile: CustomerProfile) -> EasyInputMessageParam:
    """Render the customer profile into a single agent input message."""
    segments = [
        f"- {segment.description} ({segment.status}) segment_id={segment.segment_id}"
        for segment in profile.segments
    ]
    summary = "\n".join(segments)
    timeline = profile.timeline[:3]
    recent = "\n".join(f"  * {entry['entry']} ({entry['timestamp']})" for entry in timeline)
    content = (
        "<CUSTOMER_PROFILE>\n"
        f"Name: {profile.name} ({profile.loyalty_status})\n"
        f"Loyalty ID: {profile.loyalty_id}\n"
        f"Contact: {profile.email}, {profile.phone}\n"
        f"Checked Bags: {profile.bags_checked}\n"
        f"Meal Preference: {profile.meal_preference or 'Not set'}\n"
        f"Special Assistance: {profile.special_assistance or 'None'}\n"
        "Upcoming Segments:\n"
        f"{summary}\n"
        "Recent Service Timeline:\n"
        f"{recent or '  * No service actions recorded yet.'}\n"
        "</CUSTOMER_PROFILE>"
    )

    return EasyInputMessageParam(
        type="message",
        role="user",
        content=[ResponseInputTextParam(type="input_text", text=content)],
    )


class CustomerSupportServer(ChatKitServer[dict[str, Any]]):
    """ChatKit server that powers the customer-support demo."""

    def __init__(
        self,
        agent_state: AirlineStateManager | None = None,
        agent=None,
    ) -> None:
        store = MemoryStore()
        attachment_store = LocalAttachmentStore(store)
        super().__init__(store, attachment_store=attachment_store)
        self.store = store
        self._local_attachment_store = attachment_store
        self.agent_state = agent_state or state_manager
        if agent is not None:
            self.agent = agent
        elif self.agent_state is state_manager:
            self.agent = support_agent
        else:
            self.agent = build_support_agent(self.agent_state)
        self.title_agent = title_agent
        self.thread_item_converter = CustomerSupportThreadItemConverter(
            attachment_store=attachment_store
        )
        self._action_handlers: dict[str, ActionHandler] = {
            SET_MEAL_PREFERENCE_ACTION_TYPE: self._handle_meal_preference_action,
            CANCELLATION_ACTION: self._handle_cancellation,
            FLIGHT_SELECT_ACTION_TYPE: self._handle_flight_select_action,
        }

    @property
    def attachment_uploader(self) -> LocalAttachmentStore:
        return self._local_attachment_store

    # -------------------------------------------------------------- Actions
    async def action(
        self,
        thread: ThreadMetadata,
        action: Action[str, Any],
        sender: WidgetItem | None,
        context: dict[str, Any],
    ) -> AsyncIterator[ThreadStreamEvent]:
        if sender is None or sender.thread_id != thread.id:
            return
        if self.agent_state.is_widget_consumed(thread.id, sender.id):
            return

        handler = self._action_handlers.get(action.type)
        if handler is None:
            return
        if action.type != CANCELLATION_ACTION and not _offered_on_list(sender, action):
            return

        async for event in handler(thread, action, sender, context):
            yield event

    async def _handle_cancellation(
        self,
        thread: ThreadMetadata,
        action: Action[str, Any],
        sender: WidgetItem,
        context: dict[str, Any],
    ) -> AsyncIterator[ThreadStreamEvent]:
        try:
            decision = CancellationDecision.model_validate(action.payload)
            segment = self.agent_state.scheduled_segment(thread.id, decision.segment_id)
        except ValueError:
            yield ThreadItemDoneEvent(
                item=self._assistant_message(
                    thread, "I couldn't verify that flight. Please check your itinerary.", context
                )
            )
            return

        # Bind the click to the server-stored card, including the departure time
        # and seat the traveller saw. A changed itinerary needs a new confirmation.
        expected = cancellation_card(segment).model_dump(exclude_unset=True, exclude_none=True)
        if sender.widget.model_dump(exclude_unset=True, exclude_none=True) != expected:
            yield ThreadItemDoneEvent(
                item=self._assistant_message(
                    thread,
                    "This confirmation no longer matches. Please request a new one.",
                    context,
                )
            )
            return

        if decision.choice == "cancel":
            message = self.agent_state.cancel_segment(thread.id, segment.segment_id)
        else:
            message = f"Kept {segment.description}."
        self.agent_state.mark_widget_consumed(thread.id, sender.id)
        receipt = cancellation_card(segment, receipt=message)
        yield ThreadItemReplacedEvent(
            item=sender.model_copy(update={"widget": receipt, "copy_text": message})
        )
        yield self._profile_effect(thread.id)

    async def _handle_meal_preference_action(
        self,
        thread: ThreadMetadata,
        action: Action[str, Any],
        sender: WidgetItem,
        context: dict[str, Any],
    ) -> AsyncIterator[ThreadStreamEvent]:
        payload = SetMealPreferencePayload.model_validate(action.payload)

        meal_label = meal_preference_label(payload.meal)
        self.agent_state.set_meal(thread.id, meal_label)

        self.agent_state.mark_widget_consumed(thread.id, sender.id)
        widget = build_meal_preference_widget(selected=payload.meal)
        yield ThreadItemReplacedEvent(item=sender.model_copy(update={"widget": widget}))
        yield ThreadItemDoneEvent(
            item=self._assistant_message(thread, f"Meal preference set to {meal_label}.", context)
        )

        yield self._profile_effect(thread.id)

    async def _handle_flight_select_action(
        self,
        thread: ThreadMetadata,
        action: Action[str, Any],
        sender: WidgetItem,
        context: dict[str, Any],
    ) -> AsyncIterator[ThreadStreamEvent]:
        payload = FlightSelectPayload.model_validate(action.payload)

        selected = next((opt for opt in payload.options if opt.id == payload.id), None)
        if selected is None:
            return

        seat_assignment = _pick_default_seat(payload.request.cabin)
        booking = self.agent_state.record_flight_booking(
            thread.id,
            flight_number=_generate_flight_number(payload.leg),
            date=payload.request.depart_date,
            origin=payload.request.normalized_origin(),
            destination=payload.request.normalized_destination(),
            depart_time=selected.dep_time,
            arrival_time=selected.arr_time,
            status="Scheduled",
            seat=seat_assignment,
        )

        # Commit the choice before streaming so retries cannot book the same leg twice.
        self.agent_state.mark_widget_consumed(thread.id, sender.id)
        selected_widget = build_flight_options_widget(
            [selected], payload.request, selected_id=selected.id, leg=payload.leg
        )
        yield ThreadItemReplacedEvent(item=sender.model_copy(update={"widget": selected_widget}))
        yield self._profile_effect(thread.id)
        yield ThreadItemDoneEvent(
            item=self._assistant_message(
                thread,
                f"Scheduled {booking.description}. Arrival at {booking.arrival_time}.",
                context,
            )
        )

        if payload.leg == "outbound":
            return_request = FlightSearchRequest(
                origin=payload.request.normalized_destination(),
                destination=payload.request.normalized_origin(),
                depart_date=payload.request.return_date,
                return_date=payload.request.depart_date,
                cabin=payload.request.cabin,
            )
            return_options = generate_flight_options(return_request)
            yield ThreadItemDoneEvent(
                item=self._assistant_message(
                    thread,
                    "Here are return options that line up with your trip:",
                    context,
                ),
            )
            new_widget = build_flight_options_widget(
                return_options,
                return_request,
                leg="return",
            )
            return_widget_id = self.store.generate_item_id("message", thread, context)
            yield ThreadItemDoneEvent(
                item=WidgetItem(
                    thread_id=thread.id,
                    id=return_widget_id,
                    created_at=datetime.now(),
                    widget=new_widget,
                )
            )

    # ------------------------------------------------------------- Responses
    async def respond(
        self,
        thread: ThreadMetadata,
        input_user_message: UserMessageItem | None,
        context: dict[str, Any],
    ) -> AsyncIterator[ThreadStreamEvent]:
        title_task: asyncio.Task[None] | None = None
        if input_user_message is not None and thread.title is None:
            # Start title generation alongside the first assistant reply so it
            # does not delay streaming.
            title_task = asyncio.create_task(
                self._maybe_update_thread_title(thread, input_user_message)
            )

        items_page = await self.store.load_thread_items(
            thread.id,
            None,
            20,
            "desc",
            context,
        )
        items = list(reversed(items_page.data))

        profile_item = _profile_to_input_item(self.agent_state.get_profile(thread.id))
        input_items = [profile_item] + (await self.thread_item_converter.to_agent_input(items))

        agent_context = AgentContext(
            thread=thread,
            store=self.store,
            request_context=context,
        )

        result = Runner.run_streamed(
            self.agent,
            input_items,
            context=agent_context,
        )

        async for event in stream_agent_response(agent_context, result):
            yield event

        if title_task:
            await title_task

    async def _maybe_update_thread_title(
        self, thread: ThreadMetadata, user_message: UserMessageItem | None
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

    # ------------------------------------------------------------- Dictation

    async def transcribe(
        self, audio_input: AudioInput, context: dict[str, Any]
    ) -> TranscriptionResult:
        ext = {
            "audio/webm": "webm",
            "audio/mp4": "m4a",
            "audio/ogg": "ogg",
        }.get(audio_input.media_type.strip().lower())
        if not ext:
            raise HTTPException(status_code=400, detail="Unexpected audio format")
        if not audio_input.data:
            raise HTTPException(status_code=400, detail="Empty audio upload")

        audio_file = io.BytesIO(audio_input.data)
        audio_file.name = f"audio.{ext}"
        transcription = await client.audio.transcriptions.create(
            model="gpt-transcribe", file=audio_file
        )
        return TranscriptionResult(text=transcription.text)

    # ----------------------------------------------------------------- Helpers
    def _assistant_message(
        self,
        thread: ThreadMetadata,
        text: str,
        context: dict[str, Any],
    ) -> AssistantMessageItem:
        return AssistantMessageItem(
            thread_id=thread.id,
            id=self.store.generate_item_id("message", thread, context),
            created_at=datetime.now(),
            content=[AssistantMessageContent(text=text)],
        )

    def _profile_effect(self, thread_id: str) -> ClientEffectEvent:
        return ClientEffectEvent(
            name="customer_profile/update",
            data={"threadId": thread_id, "profile": self.agent_state.to_dict(thread_id)},
        )


def create_chatkit_server() -> CustomerSupportServer:
    """Return a configured ChatKit server instance."""
    return CustomerSupportServer(
        agent_state=state_manager,
        agent=support_agent,
    )


def _generate_flight_number(leg: str) -> str:
    suffix = "1" if leg == "outbound" else "2"
    return f"OA9{suffix}7"


def _pick_default_seat(cabin: str) -> str:
    """Return a randomized seat assignment biased by fare class."""

    normalized = cabin.lower().strip()
    seat_letters = {
        "first": ["A", "D"],
        "business": ["A", "C", "D", "F"],
        "premium economy": list("ABCDEF"),
        "economy": list("ABCDEF"),
    }
    row_ranges = {
        "first": (1, 3),
        "business": (4, 9),
        "premium economy": (10, 19),
        "economy": (20, 45),
    }
    letters = seat_letters.get(normalized, list("ABCDEF"))
    start, end = row_ranges.get(normalized, (12, 38))
    row = random.randint(start, end)
    return f"{row}{random.choice(letters)}"
