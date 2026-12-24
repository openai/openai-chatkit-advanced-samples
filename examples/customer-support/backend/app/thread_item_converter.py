from chatkit.agents import ThreadItemConverter
from chatkit.types import Attachment, HiddenContextItem
from openai.types.responses import ResponseInputImageParam, ResponseInputTextParam
from openai.types.responses.response_input_item_param import Message

from .attachment_store import LocalAttachmentStore


class CustomerSupportThreadItemConverter(ThreadItemConverter):
    def __init__(self, attachment_store: LocalAttachmentStore) -> None:
        self._attachment_store = attachment_store

    async def attachment_to_message_content(
        self, attachment: Attachment
    ) -> ResponseInputImageParam:
        stored, _ = await self._attachment_store.read_file(attachment.id, context={})
        if stored.type != "image" or not stored.preview_url:
            raise ValueError("Expected an uploaded image.")
        return ResponseInputImageParam(
            type="input_image",
            image_url=str(stored.preview_url),
            detail="auto",
        )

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
