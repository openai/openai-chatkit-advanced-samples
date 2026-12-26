"""Helpers that convert ChatKit thread items into model-friendly inputs."""

from __future__ import annotations

from xml.sax.saxutils import escape

from chatkit.agents import ThreadItemConverter
from chatkit.types import HiddenContextItem, UserMessageItem, UserMessageTagContent
from openai.types.responses import ResponseInputTextParam
from openai.types.responses.response_input_item_param import Message

from .data.metro_map_store import MetroMapStore

# Keep each value on one line and represent characters forbidden by XML 1.0 visibly.
_FIELD_ESCAPES = {
    code: f"\\u{code:04x}" for code in (*range(32), 0x85, 0x2028, 0x2029, 0xFFFE, 0xFFFF)
}
_FIELD_ESCAPES[ord("\\")] = "\\\\"


def escape_field(value: str) -> str:
    return escape(value.translate(_FIELD_ESCAPES))


class _StationMention(UserMessageTagContent):
    """Keep the original label for the station details when escaping the inline @mention."""

    raw_text: str


def escape_mentions(item: UserMessageItem) -> UserMessageItem:
    # ChatKit renders tag labels verbatim in the user text. The title agent also reads them.
    content = [
        _StationMention(
            id=part.id, text=escape_field(part.text), raw_text=part.text, data=part.data
        )
        if isinstance(part, UserMessageTagContent)
        else part
        for part in item.content
    ]
    return item.model_copy(update={"content": content})


def _station_tag(heading: str, *details: str) -> ResponseInputTextParam:
    body = "\n".join(escape_field(detail) for detail in details)
    return ResponseInputTextParam(
        type="input_text", text=f"{heading}\n<STATION_TAG>\n{body}\n</STATION_TAG>"
    )


class MetroMapThreadItemConverter(ThreadItemConverter):
    """Adds HiddenContextItem support and tags for metro references."""

    def __init__(self, metro_map_store: MetroMapStore):
        self.metro_map_store = metro_map_store

    async def hidden_context_to_input(self, item: HiddenContextItem):
        return Message(
            type="message",
            content=[
                ResponseInputTextParam(
                    type="input_text",
                    text=item.content,
                )
            ],
            role="user",
        )

    async def user_message_to_input(self, item: UserMessageItem, is_last_message: bool = True):
        return await super().user_message_to_input(escape_mentions(item), is_last_message)

    async def tag_to_message_content(self, tag: UserMessageTagContent) -> ResponseInputTextParam:
        """Represent a tagged station with all inline details for the model."""
        station_id = tag.id.strip()
        station = self.metro_map_store.find_station(station_id) if station_id else None
        if not station:
            label = tag.raw_text if isinstance(tag, _StationMention) else tag.text
            return _station_tag(
                "Tagged station (not found):",
                f"name: {label.strip() or station_id}",
                "status: not found",
            )

        line_details: list[str] = []
        for line_id in station.lines:
            line = self.metro_map_store.find_line(line_id)
            if line:
                line_details.append(
                    f"- {line.name} (id={line.id}, color={line.color}, orientation={line.orientation})"
                )

        return _station_tag(
            "Tagged station with full details:",
            f"id: {station.id}",
            f"name: {station.name}",
            f"description: {station.description}",
            "lines:",
            *(line_details or ["- none"]),
        )
