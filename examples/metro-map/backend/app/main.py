"""FastAPI entrypoint wiring the ChatKit server and REST endpoints."""

from __future__ import annotations

from typing import Any

from chatkit_sample.http import chatkit_response
from chatkit_sample.sessions import install_sessions
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .request_context import RequestContext
from .server import MetroMapServer

app = FastAPI(title="Metro Map API")

get_chatkit_server = install_sessions(app, "metro", MetroMapServer)


@app.post("/chatkit")
async def chatkit_endpoint(
    request: Request, server: MetroMapServer = Depends(get_chatkit_server)
) -> Response:
    map_id = request.headers.get("map-id") or "solstice-metro"
    context = RequestContext(request=request, map_id=map_id)
    return await chatkit_response(request, server, context)


@app.get("/map")
async def read_map(
    server: MetroMapServer = Depends(get_chatkit_server),
) -> dict[str, Any]:
    return {"map": server.metro_map_store.dump_for_client()}


class StationRequest(BaseModel):
    name: str = Field(max_length=80)
    lineId: str = Field(max_length=80)


@app.post("/map/stations")
async def add_station(
    payload: StationRequest, server: MetroMapServer = Depends(get_chatkit_server)
) -> dict[str, Any]:
    try:
        metro, station = server.metro_map_store.add_station(payload.name, payload.lineId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"map": metro.model_dump(mode="json"), "stationId": station.id}
