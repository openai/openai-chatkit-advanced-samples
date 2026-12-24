"""FastAPI entrypoint wiring the ChatKit server and REST endpoints."""

from __future__ import annotations

from typing import Any

from chatkit_sample.http import chatkit_response
from chatkit_sample.sessions import install_sessions
from fastapi import Depends, FastAPI, Request
from fastapi.responses import Response

from .server import CatAssistantServer

app = FastAPI(title="ChatKit API")

get_chatkit_server = install_sessions(app, "cats", CatAssistantServer)


@app.post("/chatkit")
async def chatkit_endpoint(
    request: Request, server: CatAssistantServer = Depends(get_chatkit_server)
) -> Response:
    return await chatkit_response(request, server, {"request": request})


@app.get("/cats/{thread_id}")
async def read_cat_state(
    thread_id: str,
    server: CatAssistantServer = Depends(get_chatkit_server),
) -> dict[str, Any]:
    await server.store.load_thread(thread_id, {})
    state = await server.cat_store.load(thread_id)
    return {"cat": state.to_payload(thread_id)}
