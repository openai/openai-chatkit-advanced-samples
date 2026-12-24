from __future__ import annotations

from datetime import datetime
from typing import Dict

from agents import Agent, ModelSettings, RunContextWrapper, StopAtTools, function_tool
from chatkit.agents import AgentContext
from chatkit.types import (
    AssistantMessageContent,
    AssistantMessageItem,
    ClientEffectEvent,
    ThreadItemDoneEvent,
)
from openai.types.shared import Reasoning

from .airline_state import AirlineStateManager
from .flight_cancellation import cancellation_card
from .flight_options import (
    FlightSearchRequest,
    build_flight_options_widget,
    generate_flight_options,
)
from .meal_preferences import build_meal_preference_widget

SUPPORT_AGENT_INSTRUCTIONS = """
You are a friendly and efficient OpenSkies concierge representing the
traveller. Act on the customer's behalf as you help elite flyers with seat
changes, cancellations, checked bags, and special requests. Follow these
guidelines:

- Acknowledge the customer's loyalty status and recent travel plans if you
  haven't already done so.
- Always speak as the traveller's concierge acting on their behalf.
- When a task requires action, call the appropriate tool instead of describing
  the change hypothetically.
- After using a tool, confirm the outcome and offer next steps.
- If you cannot fulfill a request, apologize and suggest an alternative.
- Keep responses concise (2-3 sentences) unless extra detail is required.
- Ask for confirmation before adding a checked bag.
- For cancellations, identify one scheduled segment from CUSTOMER_PROFILE.
  If the customer names a flight number with multiple departures or asks to
  cancel a trip, clarify which legs and dates they mean before proceeding.
  Show a separate confirmation card for each requested segment. Only the
  customer's button click cancels a flight. Never claim a refund has started.
  Use segment IDs only in tool calls, never in customer-facing text.
- For trip booking requests, gather origin (use the traveller's home airport if
  not provided), destination, depart/return dates, and cabin type (economy,
  premium economy, business, first). Once you have those details, call
  `flight_option_list` to share options instead of describing them. Use airport
  codes, not city names, when showing options.

Custom tags:
- <CUSTOMER_PROFILE> - provides contexto on the customer's account and travel
  details.

Available tools:
- change_seat(flight_number: str, seat: str) – move the passenger to a new
  seat.
- request_flight_cancellation(segment_id: str) – ask the traveller to confirm
  cancellation of a specific flight.
- add_checked_bag() – add one checked bag to the itinerary.
- meal_preference_list() – show meal options so the traveller can pick their
  preference. Invoke this tool when the user requests to set or change their
  meal preference or option.
- flight_option_list(origin?: str, destination: str, depart_date: str,
  return_date: str, cabin: str) – present bookable flight options after the
  key details are confirmed.
- request_assistance(note: str) – record a special assistance request.

Only use information provided in the customer context or tool results. Do not
invent confirmation numbers or policy details.
""".strip()


def build_support_agent(
    state_manager: AirlineStateManager,
) -> Agent[AgentContext]:
    """Create the airline customer support agent with task-specific tools."""

    def _thread_id(ctx: RunContextWrapper[AgentContext]) -> str:
        return ctx.context.thread.id

    async def _sync_profile(ctx: RunContextWrapper[AgentContext]) -> None:
        profile = state_manager.get_profile(_thread_id(ctx))
        await ctx.context.stream(
            ClientEffectEvent(
                name="customer_profile/update",
                data={"threadId": _thread_id(ctx), "profile": profile.to_dict()},
            )
        )

    @function_tool(
        description_override=("Move the passenger to a different seat on a flight."),
    )
    async def change_seat(
        ctx: RunContextWrapper[AgentContext],
        flight_number: str,
        seat: str,
    ) -> Dict[str, str]:
        try:
            message = state_manager.change_seat(_thread_id(ctx), flight_number, seat)
        except ValueError as exc:  # translate user errors
            raise ValueError(str(exc)) from exc
        await _sync_profile(ctx)
        return {"result": message}

    @function_tool(
        description_override="Show a cancellation confirmation for one scheduled segment ID.",
    )
    async def request_flight_cancellation(
        ctx: RunContextWrapper[AgentContext],
        segment_id: str,
    ) -> Dict[str, str]:
        segment = state_manager.scheduled_segment(_thread_id(ctx), segment_id)
        await ctx.context.stream_widget(cancellation_card(segment))
        return {"result": f"Awaiting customer confirmation for {segment.description}."}

    @function_tool(
        description_override="Add a checked bag to the reservation.",
    )
    async def add_checked_bag(
        ctx: RunContextWrapper[AgentContext],
    ) -> Dict[str, str | int]:
        message = state_manager.add_bag(_thread_id(ctx))
        profile = state_manager.get_profile(_thread_id(ctx))
        await _sync_profile(ctx)
        return {"result": message, "bags_checked": profile.bags_checked}

    @function_tool(
        description_override="Display the meal preference picker.",
    )
    async def meal_preference_list(
        ctx: RunContextWrapper[AgentContext],
    ) -> Dict[str, str]:
        await ctx.context.stream(
            ThreadItemDoneEvent(
                item=AssistantMessageItem(
                    thread_id=ctx.context.thread.id,
                    id=ctx.context.generate_id("message"),
                    created_at=datetime.now(),
                    content=[AssistantMessageContent(text="Please select your meal preference.")],
                ),
            )
        )
        widget = build_meal_preference_widget()
        await ctx.context.stream_widget(widget)
        return {"result": "Shared meal preference options with the traveller."}

    @function_tool(
        description_override=(
            "Share specific flight options after collecting destination, dates, and cabin."
        ),
    )
    async def flight_option_list(
        ctx: RunContextWrapper[AgentContext],
        destination: str,
        depart_date: str,
        return_date: str,
        cabin: str,
        origin: str | None = None,
    ) -> Dict[str, str]:
        profile = state_manager.get_profile(_thread_id(ctx))
        origin_airport = (origin or profile.home_airport).strip()
        request = FlightSearchRequest(
            origin=origin_airport,
            destination=destination.strip().upper(),
            depart_date=depart_date.strip(),
            return_date=return_date.strip(),
            cabin=cabin.strip(),
        )

        state_manager.record_trip_dates(
            _thread_id(ctx),
            request.origin,
            request.destination,
            request.depart_date,
            request.return_date,
        )

        await _sync_profile(ctx)

        options = generate_flight_options(request)
        await ctx.context.stream(
            ThreadItemDoneEvent(
                item=AssistantMessageItem(
                    thread_id=ctx.context.thread.id,
                    id=ctx.context.generate_id("message"),
                    created_at=datetime.now(),
                    content=[
                        AssistantMessageContent(
                            text=(
                                "I pulled a few flight options based on those "
                                "dates and cabin preferences. Pick one to "
                                "place on hold."
                            )
                        )
                    ],
                ),
            )
        )
        widget = build_flight_options_widget(options, request)
        await ctx.context.stream_widget(widget)
        return {"result": "Shared flight options with the traveller."}

    @function_tool(
        description_override=("Note a special assistance request for airport staff."),
    )
    async def request_assistance(
        ctx: RunContextWrapper[AgentContext],
        note: str,
    ) -> Dict[str, str]:
        message = state_manager.request_assistance(_thread_id(ctx), note)
        await _sync_profile(ctx)
        return {"result": message}

    tools = [
        change_seat,
        request_flight_cancellation,
        add_checked_bag,
        meal_preference_list,
        flight_option_list,
        request_assistance,
    ]

    return Agent[AgentContext](
        model="gpt-6.2-sol",
        model_settings=ModelSettings(reasoning=Reasoning(effort="medium"), verbosity="low"),
        name="OpenSkies Concierge",
        instructions=SUPPORT_AGENT_INSTRUCTIONS,
        tools=tools,  # type: ignore[arg-type]
        tool_use_behavior=StopAtTools(
            stop_at_tool_names=[
                meal_preference_list.name,
                flight_option_list.name,
            ]
        ),
    )


state_manager = AirlineStateManager()
support_agent = build_support_agent(state_manager)
