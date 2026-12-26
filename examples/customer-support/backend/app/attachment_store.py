from __future__ import annotations

import asyncio
import base64
from secrets import token_urlsafe
from typing import Any

import pyvips
from chatkit.store import AttachmentStore
from chatkit.types import (
    Attachment,
    AttachmentCreateParams,
    AttachmentUploadDescriptor,
    ImageAttachment,
)
from chatkit_sample.store import MemoryStore
from fastapi import HTTPException, status
from pydantic import AnyUrl
from starlette.requests import Request

MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024
MAX_SESSION_BYTES = 10 * 1024 * 1024
# Uploaded images must not outlive their session in libvips' operation cache.
pyvips.cache_set_max(0)
IMAGE_LOADERS = {
    "image/png": pyvips.Image.pngload_buffer,
    "image/jpeg": pyvips.Image.jpegload_buffer,
    "image/webp": pyvips.Image.webpload_buffer,
}


def _animated_png(data: bytes) -> bool:
    # libvips reads only the default frame of an APNG. The animation control
    # chunk, if present, must precede the first image data chunk.
    offset = 8  # PNG signature
    while offset + 12 <= len(data):
        kind = data[offset + 4 : offset + 8]
        if kind == b"acTL":
            return True
        if kind == b"IDAT":
            return False
        offset += 12 + int.from_bytes(data[offset : offset + 4], "big")
    return False


def _check_image(data: bytes, mime: str) -> None:
    try:
        # Only invoke the selected format's decoder. Read the header first,
        # then force a sequential decode without allocating a second full image.
        image = IMAGE_LOADERS[mime](data, access="sequential", fail_on="warning")
        animated = image.get_n_pages() != 1 or (mime == "image/png" and _animated_png(data))
        if animated or image.width * image.height > 16_000_000:
            raise HTTPException(415, "Choose a still image up to 16 megapixels.")
        image.avg()
    except pyvips.Error as exc:
        raise HTTPException(415, "Invalid image or incorrect image format.") from exc


class LocalAttachmentStore(AttachmentStore[dict[str, Any]]):
    """In-memory attachment store suitable for local demos."""

    def __init__(
        self,
        store: MemoryStore,
        max_bytes: int = MAX_ATTACHMENT_BYTES,
    ) -> None:
        self.store = store
        self.max_bytes = max_bytes
        self.download_lock = asyncio.Lock()

    def generate_attachment_id(self, mime_type: str, context: dict[str, Any]) -> str:
        return f"atc_{token_urlsafe(16)}"

    async def create_attachment(
        self,
        input: AttachmentCreateParams,
        context: dict[str, Any],
    ) -> Attachment:
        if len(self.store.attachments) >= 20:
            raise HTTPException(413, "Delete an attachment or conversation before adding more.")
        if not input.name.strip() or len(input.name) > 255:
            raise HTTPException(400, "Invalid filename.")
        self._validate_size(input.size, self.max_bytes)
        self._validate_mime_type(input.mime_type)
        request = self._require_request(context)

        attachment_id = self.generate_attachment_id(input.mime_type, context)
        upload_url = self._build_url(request, "upload_attachment", attachment_id)
        preview_url = self._build_url(request, "download_attachment", attachment_id)

        return ImageAttachment(
            id=attachment_id,
            name=input.name,
            mime_type=input.mime_type,
            upload_descriptor=AttachmentUploadDescriptor(url=upload_url, method="POST"),
            preview_url=preview_url,
        )

    async def delete_attachment(self, attachment_id: str, context: dict[str, Any]) -> None:
        # ChatKit deletes the attachment record next. There is no separate file.
        pass

    def upload_limit(self, attachment: Attachment) -> int:
        if attachment.upload_descriptor is None:
            raise HTTPException(409, "This attachment has already been uploaded.")
        used = sum((item.metadata or {}).get("size", 0) for item in self.store.attachments.values())
        if used >= MAX_SESSION_BYTES:
            raise HTTPException(413, "Attachments are limited to 10 MiB per session.")
        return min(self.max_bytes, MAX_SESSION_BYTES - used)

    async def write_file(
        self,
        attachment_id: str,
        data: bytes,
        context: dict[str, Any],
    ) -> Attachment:
        attachment = await self.store.load_attachment(attachment_id, context)
        self._validate_size(len(data), self.upload_limit(attachment))
        mime = attachment.mime_type
        await asyncio.to_thread(_check_image, data, mime)

        # The preview is also the model input. Keep just that copy and charge
        # the session for the actual file size, regardless of the declared size.
        encoded = base64.b64encode(data).decode("ascii")
        attachment = attachment.model_copy(
            update={
                "upload_descriptor": None,
                "preview_url": AnyUrl(f"data:{mime};base64,{encoded}"),
                "metadata": {"size": len(data)},
            }
        )
        await self.store.save_attachment(attachment, context=context)
        return attachment

    async def load_image(self, attachment_id: str, context: dict[str, Any]) -> ImageAttachment:
        attachment = await self.store.load_attachment(attachment_id, context)
        if (
            attachment.type != "image"
            or attachment.upload_descriptor is not None
            or attachment.preview_url.scheme != "data"
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Attachment has not been uploaded yet.",
            )
        return attachment

    async def read_file(
        self, attachment_id: str, context: dict[str, Any]
    ) -> tuple[ImageAttachment, bytes]:
        attachment = await self.load_image(attachment_id, context)
        encoded = str(attachment.preview_url).partition(",")[2]
        return attachment, base64.b64decode(encoded, validate=True)

    def _build_url(self, request: Request, route_name: str, attachment_id: str):
        return str(request.url_for(route_name, attachment_id=attachment_id))

    def _validate_mime_type(self, mime_type: str) -> None:
        if mime_type not in IMAGE_LOADERS:
            raise HTTPException(415, "Choose a PNG, JPEG or WebP image.")

    @staticmethod
    def _validate_size(size: int, limit: int) -> None:
        if size <= 0:
            raise HTTPException(400, "Attachment payload is required.")
        if size > limit:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Attachment exceeds the upload limit.",
            )

    def _require_request(self, context: dict[str, Any]) -> Request:
        request = context.get("request")
        if request is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Attachment requests must include HTTP context.",
            )
        return request
