from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

from chatkit.server import StreamingResult
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.responses import JSONResponse

from .server import CustomerSupportServer, create_chatkit_server

DEFAULT_THREAD_ID = "demo_default_thread"

app = FastAPI(title="ChatKit Customer Support API")

customer_support_server: CustomerSupportServer = create_chatkit_server()


def get_server() -> CustomerSupportServer:
    return customer_support_server


@app.post("/support/chatkit")
async def chatkit_endpoint(
    request: Request, server: CustomerSupportServer = Depends(get_server)
) -> Response:
    payload = await request.body()
    result = await server.process(payload, {"request": request})
    if isinstance(result, StreamingResult):
        return StreamingResponse(result, media_type="text/event-stream")
    if hasattr(result, "json"):
        return Response(content=result.json, media_type="application/json")
    return JSONResponse(result)


async def _read_upload(request: Request, limit: int) -> bytes:
    multipart = request.headers.get("content-type", "").lower().startswith("multipart/form-data")

    async def chunks() -> AsyncGenerator[bytes, None]:
        # Allow a little space for the multipart headers and boundary.
        remaining = limit + (16 * 1024 if multipart else 0)
        async for chunk in request.stream():
            remaining -= len(chunk)
            if remaining < 0:
                raise HTTPException(413, "Attachment exceeds the upload limit.")
            yield chunk

    if not multipart:
        data = bytearray()
        async for chunk in chunks():
            data.extend(chunk)
        return bytes(data)

    parser = MultiPartParser(request.headers, chunks(), max_files=1, max_fields=0)
    try:
        form = await parser.parse()
    except MultiPartException as exc:
        raise HTTPException(400, "Invalid multipart upload.") from exc
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise HTTPException(400, "Expected a file field.")
        return await file.read(limit + 1)
    finally:
        await form.close()


@app.api_route(
    "/support/attachments/{attachment_id}/upload",
    methods=["POST", "PUT"],
    name="upload_attachment",
)
async def upload_attachment(
    attachment_id: str,
    request: Request,
    server: CustomerSupportServer = Depends(get_server),
) -> dict[str, Any]:
    data = await _read_upload(request, server.attachment_uploader.max_bytes)
    attachment = await server.attachment_uploader.write_file(
        attachment_id, data, {"request": request}
    )
    return attachment.model_dump(mode="json")


@app.get(
    "/support/attachments/{attachment_id}/content",
    name="download_attachment",
)
async def download_attachment(
    attachment_id: str,
    request: Request,
    server: CustomerSupportServer = Depends(get_server),
) -> Response:
    attachment, data = await server.attachment_uploader.read_file(
        attachment_id, {"request": request}
    )
    return Response(
        content=data,
        media_type=attachment.mime_type,
        headers={
            "Cache-Control": "private, max-age=600",
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _thread_param(thread_id: str | None) -> str:
    return thread_id or DEFAULT_THREAD_ID


@app.get("/support/customer")
async def customer_snapshot(
    thread_id: str | None = Query(
        None,
        description="ChatKit thread identifier",
    ),
    server: CustomerSupportServer = Depends(get_server),
) -> dict[str, Any]:
    key = _thread_param(thread_id)
    data = server.agent_state.to_dict(key)
    return {"customer": data}


@app.get("/support/health")
async def health_check() -> dict[str, str]:
    return {"status": "healthy"}
