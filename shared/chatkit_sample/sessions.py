"""Anonymous browser sessions for the single-process, loopback-only demos."""

import asyncio
import re
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from secrets import token_urlsafe
from time import monotonic
from typing import Generic, TypeVar

from chatkit.store import NotFoundError
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse

Server = TypeVar("Server")
MAX_SESSIONS = 32
IDLE_SECONDS = 60 * 60


@dataclass
class Session(Generic[Server]):
    server: Server
    last_used: float = field(default_factory=monotonic)
    writes: asyncio.Lock = field(default_factory=asyncio.Lock)


def _local_request(request: Request) -> bool:
    hosts = request.headers.getlist("host")
    if len(hosts) != 1:
        return False
    host = re.fullmatch(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::([0-9]{1,5}))?", hosts[0])
    if not host or (host[1] and not 1 <= int(host[1]) <= 65535):
        return False
    origin = request.headers.getlist("origin")
    site = request.headers.getlist("sec-fetch-site")
    return (not origin or origin == [f"{request.url.scheme}://{hosts[0]}"]) and (
        not site or site in (["same-origin"], ["none"])
    )


def install_sessions(app: FastAPI, name: str, factory: Callable[[], Server]):
    """Return a FastAPI dependency that provides a private server for each session."""
    cookie = f"chatkit_{name}"
    sessions: dict[str, Session[Server]] = {}

    @app.exception_handler(NotFoundError)
    async def missing(request: Request, exc: NotFoundError) -> Response:
        return JSONResponse({"detail": "Not found"}, status_code=404)

    @app.middleware("http")
    async def session_middleware(request: Request, call_next) -> Response:
        if not _local_request(request):
            return Response(status_code=403)

        now = monotonic()
        for key, entry in list(sessions.items()):
            if not entry.writes.locked() and now - entry.last_used >= IDLE_SECONDS:
                del sessions[key]

        session = sessions.get(request.cookies.get(cookie, ""))
        if session:
            session.last_used = now
        request.state.session = session
        request.state.new_token = None
        try:
            response = await call_next(request)
        except BaseException:
            # A disconnect while reading the first request leaves no cookie.
            if token := request.state.new_token:
                sessions.pop(token, None)
            raise
        response.headers["Cache-Control"] = "no-store"
        if token := request.state.new_token:
            if 200 <= response.status_code < 300:
                response.set_cookie(
                    cookie,
                    token,
                    httponly=True,
                    samesite="strict",
                    secure=request.url.scheme == "https",
                )
            else:
                sessions.pop(token, None)
        return response

    async def get_server(request: Request) -> AsyncIterator[Server]:
        session: Session[Server] | None = request.state.session
        if request.method == "GET":
            # Initial panel GETs can race ChatKit startup. They never set cookies.
            yield session.server if session else factory()
            return
        if session is None:
            # Reserve capacity before starting work. Never evict another browser's
            # live conversation, and never adopt a client-supplied identifier.
            if len(sessions) >= MAX_SESSIONS:
                raise HTTPException(503, "Demo session limit reached")
            token = token_urlsafe(32)
            request.state.new_token = token
            session = sessions[token] = Session(factory())
        # FastAPI keeps request-scoped dependencies open through the last SSE
        # event. A late title save cannot undo a concurrent rename or deletion.
        async with session.writes:
            try:
                yield session.server
            finally:
                session.last_used = monotonic()

    return get_server
