"""Handle ChatKit requests consistently, including lazy streaming operations."""

from base64 import b64decode
from collections.abc import AsyncIterator
from typing import Any

from chatkit.server import ChatKitServer, StreamingResult
from chatkit.store import NotFoundError
from chatkit.types import (
    AttachmentsCreateReq,
    AttachmentsDeleteReq,
    ChatKitReq,
    ErrorEvent,
    InputTranscribeReq,
    ItemsFeedbackReq,
    ThreadsAddUserMessageReq,
    ThreadsCreateReq,
    ThreadsSyncCustomActionReq,
)
from fastapi import HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import TypeAdapter, ValidationError

REQUEST = TypeAdapter(ChatKitReq)


async def read_body(request: Request, limit: int) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(413, "Request too large")
        body.extend(chunk)
    return bytes(body)


async def _validate_targets(server: ChatKitServer, operation: ChatKitReq, context: Any) -> None:
    # Some operations (feedback, retry and lazy streams) don't look up all
    # their targets before returning success or changing state.
    store = server.store
    params = operation.params
    limit = getattr(params, "limit", None)
    if limit is not None and not 1 <= limit <= 100:
        raise HTTPException(400, "Page size must be between 1 and 100")
    thread_id = getattr(params, "thread_id", None)
    if thread_id is not None:
        await store.load_thread(thread_id, context)
        item_id = getattr(params, "item_id", None)
        if item_id is not None:
            await store.load_item(thread_id, item_id, context)
    if isinstance(operation, ItemsFeedbackReq):
        for item_id in operation.params.item_ids:
            await store.load_item(operation.params.thread_id, item_id, context)
    if isinstance(operation, ThreadsSyncCustomActionReq):
        raise HTTPException(400, "Use streaming actions in this sample")

    if isinstance(operation, (ThreadsCreateReq, ThreadsAddUserMessageReq)):
        ids = operation.params.input.attachments
        if len(ids) > 5 or len(set(ids)) != len(ids):
            raise HTTPException(400, "Choose up to five distinct files")
        for attachment_id in ids:
            attachment = await store.load_attachment(attachment_id, context)
            if attachment.thread_id is not None or attachment.upload_descriptor is not None:
                raise NotFoundError()
    if isinstance(operation, AttachmentsDeleteReq):
        attachment = await store.load_attachment(operation.params.attachment_id, context)
        if attachment.thread_id is not None:
            raise HTTPException(409, "Delete the conversation to remove a sent file")
    if (
        isinstance(operation, (AttachmentsCreateReq, InputTranscribeReq))
        and not server.attachment_store
    ):
        raise HTTPException(400, "Uploads and dictation are unavailable in this sample")
    if isinstance(operation, InputTranscribeReq):
        try:
            b64decode(operation.params.audio_base64, validate=True)
        except ValueError as exc:
            raise HTTPException(400, "Invalid audio encoding") from exc


async def _events(result: StreamingResult) -> AsyncIterator[bytes]:
    try:
        async for event in result:
            yield event
    except (NotFoundError, ValueError):
        # The HTTP status can no longer change once the stream has begun.
        error = ErrorEvent(message="Unable to complete this request. Reload the conversation.")
        yield f"data: {error.model_dump_json()}\n\n".encode()


async def chatkit_response(request: Request, server: ChatKitServer, context: Any) -> Response:
    # Dictation is base64 encoded in JSON. Limit the body before buffering it.
    payload = await read_body(request, (8 if server.attachment_store else 1) * 1024 * 1024)
    try:
        operation = REQUEST.validate_json(payload)
    except ValidationError as exc:
        raise HTTPException(400, "Invalid ChatKit request") from exc
    await _validate_targets(server, operation, context)
    try:
        result = await server.process(payload, context)
    except ValueError as exc:
        raise HTTPException(400, "Invalid ChatKit request") from exc
    if isinstance(result, StreamingResult):
        return StreamingResponse(
            _events(result), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )
    return Response(result.json, media_type="application/json")
