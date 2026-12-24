from __future__ import annotations

import base64
from typing import Any

from chatkit.store import AttachmentStore, NotFoundError
from chatkit.types import (
    Attachment,
    AttachmentCreateParams,
    AttachmentUploadDescriptor,
    ImageAttachment,
)
from fastapi import HTTPException, status
from pydantic import AnyUrl
from starlette.requests import Request

from .memory_store import MemoryStore

MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024
IMAGE_SIGNATURES = {
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
    "image/webp": b"RIFF",
}


class LocalAttachmentStore(AttachmentStore[dict[str, Any]]):
    """In-memory attachment store suitable for local demos."""

    def __init__(
        self,
        store: MemoryStore,
        max_bytes: int = MAX_ATTACHMENT_BYTES,
    ) -> None:
        self.store = store
        self.max_bytes = max_bytes
        self._files: dict[str, bytes] = {}

    async def create_attachment(
        self,
        input: AttachmentCreateParams,
        context: dict[str, Any],
    ) -> Attachment:
        self._validate_size(input.size)
        self._validate_mime_type(input.mime_type)
        request = self._require_request(context)

        attachment_id = self.generate_attachment_id(input.mime_type, context)
        upload_url = self._build_url(request, "upload_attachment", attachment_id)
        preview_url = self._build_url(request, "download_attachment", attachment_id)

        attachment = ImageAttachment(
            id=attachment_id,
            name=input.name,
            mime_type=input.mime_type,
            upload_descriptor=AttachmentUploadDescriptor(url=upload_url, method="POST"),
            preview_url=preview_url,
        )
        return attachment

    async def delete_attachment(self, attachment_id: str, context: dict[str, Any]) -> None:
        self._files.pop(attachment_id, None)

    async def write_file(
        self,
        attachment_id: str,
        data: bytes,
        context: dict[str, Any],
    ) -> Attachment:
        self._validate_size(len(data))
        attachment = await self._load_attachment_or_404(attachment_id, context)
        if attachment.upload_descriptor is None:
            raise HTTPException(409, "This attachment has already been uploaded.")
        mime = attachment.mime_type
        if not data.startswith(IMAGE_SIGNATURES[mime]) or (
            mime == "image/webp" and data[8:12] != b"WEBP"
        ):
            raise HTTPException(415, "Image header does not match the selected format.")

        self._files[attachment_id] = data
        encoded = base64.b64encode(data).decode("ascii")
        attachment = attachment.model_copy(
            update={
                "upload_descriptor": None,
                "preview_url": AnyUrl(f"data:{mime};base64,{encoded}"),
            }
        )
        await self.store.save_attachment(attachment, context=context)
        return attachment

    async def read_file(
        self, attachment_id: str, context: dict[str, Any]
    ) -> tuple[Attachment, bytes]:
        attachment = await self._load_attachment_or_404(attachment_id, context)
        if attachment_id not in self._files:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Attachment has not been uploaded yet.",
            )
        return attachment, self._files[attachment_id]

    def _build_url(self, request: Request, route_name: str, attachment_id: str):
        return str(request.url_for(route_name, attachment_id=attachment_id))

    def _validate_mime_type(self, mime_type: str) -> None:
        if mime_type not in IMAGE_SIGNATURES:
            raise HTTPException(415, "Choose a PNG, JPEG or WebP image.")

    def _validate_size(self, size: int) -> None:
        if size <= 0:
            raise HTTPException(400, "Attachment payload is required.")
        if size > self.max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Attachments are limited to 5 MB in this demo.",
            )

    def _require_request(self, context: dict[str, Any]) -> Request:
        request = context.get("request")
        if request is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Attachment requests must include HTTP context.",
            )
        return request

    async def _load_attachment_or_404(
        self, attachment_id: str, context: dict[str, Any]
    ) -> Attachment:
        try:
            return await self.store.load_attachment(attachment_id, context=context)
        except NotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Attachment {attachment_id} does not exist.",
            ) from exc
