"""Confirmation cards for individual flight segments."""

from typing import Literal

from chatkit.widgets import WidgetRoot, WidgetTemplate
from pydantic import BaseModel

from .airline_state import FlightSegment

CANCELLATION_ACTION = "flight.cancellation"
_template = WidgetTemplate.from_file("flight_cancellation.widget")


class CancellationDecision(BaseModel):
    segment_id: str
    choice: Literal["cancel", "keep"]


def cancellation_card(segment: FlightSegment, *, receipt: str | None = None) -> WidgetRoot:
    return _template.build(
        {
            "text": receipt or f"Cancel only {segment.description}?",
            "resolved": receipt is not None,
            "actionType": CANCELLATION_ACTION,
            "segmentId": segment.segment_id,
        }
    )
