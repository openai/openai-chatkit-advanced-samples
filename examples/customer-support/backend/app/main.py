from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

from chatkit_sample.http import chatkit_response
from chatkit_sample.sessions import install_sessions
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import Response
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .server import CustomerSupportServer

DEFAULT_THREAD_ID = "demo_default_thread"

app = FastAPI(title="ChatKit Customer Support API")

get_server = install_sessions(app, "support", CustomerSupportServer)


@app.post("/support/chatkit")
async def chatkit_endpoint(
    request: Request, server: CustomerSupportServer = Depends(get_server)
) -> Response:
    return await chatkit_response(request, server, {"request": request})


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
    except (MultiPartException, ValueError) as exc:
        raise HTTPException(400, "Invalid multipart upload.") from exc
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise HTTPException(400, "Expected a file field.")
        if file.size is None or file.size > limit:
            raise HTTPException(413, "Attachment exceeds the upload limit.")
        return await file.read(limit)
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
    context = {"request": request}
    attachment = await server.store.load_attachment(attachment_id, context)
    uploader = server.attachment_uploader
    data = await _read_upload(request, uploader.upload_limit(attachment))
    uploaded = await uploader.write_file(attachment_id, data, context)
    return uploaded.model_dump(mode="json", context={"exclude_metadata": True})


async def _download_server(
    server: CustomerSupportServer = Depends(get_server),
) -> AsyncGenerator[CustomerSupportServer, None]:
    # Starlette 1.10 waits for the outer response send before FastAPI closes
    # this dependency. Limit decoded downloads independently of session writes.
    async with server.attachment_uploader.download_lock:
        yield server


@app.get(
    "/support/attachments/{attachment_id}/content",
    name="download_attachment",
)
async def download_attachment(
    attachment_id: str,
    request: Request,
    server: CustomerSupportServer = Depends(_download_server),
) -> Response:
    attachment, data = await server.attachment_uploader.read_file(
        attachment_id, {"request": request}
    )
    return Response(
        content=data,
        media_type=attachment.mime_type,
        headers={
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.get("/support/customer")
async def customer_snapshot(
    thread_id: str | None = Query(
        None,
        description="ChatKit thread identifier",
    ),
    server: CustomerSupportServer = Depends(get_server),
) -> dict[str, Any]:
    if thread_id is not None:
        await server.store.load_thread(thread_id, {})
    data = server.agent_state.to_dict(thread_id or DEFAULT_THREAD_ID)
    return {"customer": data}


@app.get("/support/health")
async def health_check() -> dict[str, str]:
    return {"status": "healthy"}
