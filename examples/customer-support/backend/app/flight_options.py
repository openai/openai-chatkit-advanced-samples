from __future__ import annotations

import re
from datetime import date
from typing import Literal

from chatkit.actions import Action
from chatkit.widgets import WidgetRoot, WidgetTemplate
from pydantic import BaseModel

FlightCabin = Literal["economy", "premium economy", "business", "first"]

FLIGHT_SELECT_ACTION_TYPE = "flight.select"
FlightLeg = Literal["outbound", "return"]


class FlightSearchRequest(BaseModel):
    """Minimal search context used to render flight options."""

    origin: str
    destination: str
    depart_date: str
    return_date: str
    cabin: str

    def search_error(self) -> str | None:
        """Check a new search before the return picker swaps the two dates."""
        if not all(re.fullmatch("[A-Z]{3}", code) for code in (self.origin, self.destination)):
            return "Please provide a three-letter airport code for each airport."
        if self.origin == self.destination:
            return "Which two different airports would you like to fly between?"
        date_error = "Please provide valid departure and return dates in YYYY-MM-DD format."
        try:
            departure = date.fromisoformat(self.depart_date)
            returning = date.fromisoformat(self.return_date)
        except ValueError:
            return date_error
        if departure.isoformat() != self.depart_date or returning.isoformat() != self.return_date:
            return date_error
        if returning < departure:
            return "Please choose a return date on or after your departure."
        return None


class FlightOption(BaseModel):
    """Single flight option shown in the picker."""

    id: str
    from_airport: str
    to_airport: str
    dep_time: str
    arr_time: str
    date_label: str
    cabin: str

    model_config = {"populate_by_name": True}


class FlightSelectPayload(BaseModel):
    """Payload sent when the user taps a flight option."""

    id: str
    options: list[FlightOption]
    request: FlightSearchRequest
    leg: FlightLeg = "outbound"


FlightSelectAction = Action[Literal["flight.select"], FlightSelectPayload]
flight_options_template = WidgetTemplate.from_file("flight_options.widget")


def _same_day_returns(outbound: FlightOption, options: list[FlightOption]) -> list[FlightOption]:
    # Both times are local to the same airport and use zero-padded HH:MM.
    if outbound.arr_time.endswith(" (+1)"):
        return []
    return [option for option in options if option.dep_time > outbound.arr_time]


def generate_flight_options(
    request: FlightSearchRequest,
    *,
    outbound: FlightOption | None = None,
) -> list[FlightOption]:
    """Return a small set of plausible flight options for the widget."""

    departure = date.fromisoformat(request.depart_date)
    date_label = f"{departure.strftime('%a, %b ')}{departure.day}"
    cabin_label = request.cabin.title()
    options = [
        FlightOption(
            id="flight-morning",
            from_airport=request.origin,
            to_airport=request.destination,
            dep_time="08:10",
            arr_time="16:40",
            date_label=date_label,
            cabin=cabin_label,
        ),
        FlightOption(
            id="flight-midday",
            from_airport=request.origin,
            to_airport=request.destination,
            dep_time="12:35",
            arr_time="21:05",
            date_label=date_label,
            cabin=cabin_label,
        ),
        FlightOption(
            id="flight-late",
            from_airport=request.origin,
            to_airport=request.destination,
            dep_time="21:55",
            arr_time="06:20 (+1)",
            date_label=date_label,
            cabin=cabin_label,
        ),
    ]
    if request.depart_date != request.return_date:
        return options
    if outbound is not None:
        return _same_day_returns(outbound, options)
    # Only offer outbound flights that still leave a way back that day.
    return [option for option in options if _same_day_returns(option, options)]


def build_flight_options_widget(
    options: list[FlightOption],
    request: FlightSearchRequest,
    *,
    selected_id: str | None = None,
    leg: FlightLeg = "outbound",
) -> WidgetRoot:
    """Render the flight picker widget with the .widget template."""

    payload = {
        "options": [option.model_dump() for option in options],
        "request": request.model_dump(mode="json"),
        "selectedId": selected_id,
        "leg": leg,
        "actionType": FLIGHT_SELECT_ACTION_TYPE,
    }
    return flight_options_template.build(payload)
