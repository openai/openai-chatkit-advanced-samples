"""Run a ChatKit reply and optional title generation for the lifetime of one stream."""

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from agents import Agent, AgentsException, ModelSettings, Runner, TResponseInputItem
from anyio import CancelScope
from chatkit.agents import AgentContext, ResponseStreamConverter, stream_agent_response
from chatkit.errors import ErrorCode, StreamError
from chatkit.types import ErrorEvent, ThreadStreamEvent, UserMessageItem
from openai import OpenAIError

logger = logging.getLogger(__name__)


def _run_config() -> dict[str, Any]:
    # The samples send their own history. Keep prompts, uploads and tool results out of traces.
    # Passing options lets the SDK create and close its own model provider.
    return {"tracing_disabled": True, "model_settings": ModelSettings(store=False)}


async def _generate_title(agent: Agent, text: str) -> str | None:
    try:
        async with asyncio.timeout(15):
            run = await Runner.run(agent, input=text, run_config=_run_config())
    except (OpenAIError, AgentsException, TimeoutError):
        logger.warning("Could not generate a conversation title")
        return None

    # Bound titles even in languages without spaces.
    title = " ".join((run.final_output or "").split()[:5]).strip(" .!?。！？")
    title = (title[:1].upper() + title[1:])[:80].rstrip()
    return title if any(char.isalnum() for char in title) else None


@asynccontextmanager
async def agent_stream(
    agent: Agent,
    input_items: list[TResponseInputItem],
    context: AgentContext,
    *,
    title_agent: Agent | None = None,
    message: UserMessageItem | None = None,
    converter: ResponseStreamConverter | None = None,
) -> AsyncGenerator[AsyncIterator[ThreadStreamEvent], None]:
    """Cancel background work if the client leaves or a tool fails during streaming."""
    result = Runner.run_streamed(agent, input_items, context=context, run_config=_run_config())
    stream = stream_agent_response(
        context, result, converter=converter or ResponseStreamConverter()
    )
    pending = None
    finished = False

    async def events() -> AsyncIterator[ThreadStreamEvent]:
        nonlocal pending, finished
        # ChatKit waits on two readers (agent and tool events). Let it settle both
        # before propagating client cancellation to avoid orphaning either reader.
        while True:
            pending = asyncio.ensure_future(anext(stream, None))
            event = await asyncio.shield(pending)
            if event is None:
                finished = True
                return
            yield event

    title_task = None
    try:
        if title_agent and message and context.thread.title is None:
            # Only the reply needs images and tool context.
            text = " ".join(part.text for part in message.content).strip()
            if text:
                title_task = asyncio.create_task(_generate_title(title_agent, text[:1000]))

        yield events()
        if finished and title_task:
            title = await title_task
            if title and context.thread.title is None:
                # ChatKit persists and emits this change at the end of the reply.
                context.thread.title = title
    except (OpenAIError, AgentsException) as exc:
        # ChatKit logs unexpected exceptions, which may include upstream request data.
        logger.warning("Reply failed (%s)", type(exc).__name__)
        raise StreamError(ErrorCode.STREAM_ERROR, allow_retry=False) from None
    finally:
        if not finished:
            result.cancel()
            if title_task:
                title_task.cancel()
            # Starlette cancels the request scope on disconnect. Finish cleanup
            # inside a shield so subsequent awaits can still make progress.
            with CancelScope(shield=True):
                if title_task:
                    await asyncio.gather(title_task, return_exceptions=True)
                if pending:
                    await asyncio.gather(pending, return_exceptions=True)
                # Drain the original reader. If conversion failed, a tool-event
                # reader may still be waiting for one final event.
                async for _ in stream:
                    pass
                await context.stream(ErrorEvent())
