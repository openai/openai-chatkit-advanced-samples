"""ChatKit server wiring for the customer-support experience."""

from __future__ import annotations

import json
import random
from datetime import datetime
from typing import Any, AsyncIterator, Callable

from chatkit.agents import AgentContext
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
from chatkit_sample.store import MemoryStore
from chatkit_sample.stream import agent_stream
from fastapi import HTTPException
from openai import AsyncOpenAI, OpenAIError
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
from .support_agent import build_support_agent
from .thread_item_converter import CustomerSupportThreadItemConverter
from .title_agent import title_agent

MAX_AUDIO_BYTES = 5 * 1024 * 1024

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
    # Share the panel's facts and keep only the three most recent service actions.
    data = profile.to_dict()
    data["timeline"] = [entry["entry"] for entry in profile.timeline[:3]]
    content = f"<CUSTOMER_PROFILE>\n{json.dumps(data, ensure_ascii=False)}\n</CUSTOMER_PROFILE>"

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
        self.agent_state = agent_state or AirlineStateManager()
        self.store.on_delete = self.agent_state.delete
        self.agent = agent if agent is not None else build_support_agent(self.agent_state)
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
            origin=payload.request.origin,
            destination=payload.request.destination,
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
                origin=payload.request.destination,
                destination=payload.request.origin,
                depart_date=payload.request.return_date,
                return_date=payload.request.depart_date,
                cabin=payload.request.cabin,
            )
            return_options = generate_flight_options(return_request, outbound=selected)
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

        async with agent_stream(
            self.agent,
            input_items,
            agent_context,
            title_agent=title_agent,
            message=input_user_message,
        ) as events:
            async for event in events:
                yield event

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

        if len(audio_input.data) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="Audio uploads are limited to 5 MiB")

        try:
            async with AsyncOpenAI(timeout=30, max_retries=0) as client:
                transcription = await client.audio.transcriptions.create(
                    model="gpt-transcribe", file=(f"audio.{ext}", audio_input.data)
                )
        except OpenAIError as exc:
            raise HTTPException(502, "Could not transcribe the recording") from exc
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
