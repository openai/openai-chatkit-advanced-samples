"""Run the sample API without inference on an ephemeral loopback port."""

import os
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
from chatkit.types import AssistantMessageContent, AssistantMessageItem, ThreadItemDoneEvent

os.environ["OPENAI_API_KEY"] = "offline-test"
os.environ["OPENAI_AGENTS_DISABLE_TRACING"] = "1"

from app import server
from app.main import app


async def respond(self, thread, input_user_message, context):
    """Keep ChatKit's real request, store and streaming code. Skip inference."""
    yield ThreadItemDoneEvent(
        item=AssistantMessageItem(
            id=self.store.generate_item_id("message", thread, context),
            thread_id=thread.id,
            created_at=datetime.now(UTC),
            content=[AssistantMessageContent(text="Synthetic reply")],
        )
    )


SAMPLE = Path.cwd().parent.name
server_name = {
    "cat-lounge": "CatAssistantServer",
    "customer-support": "CustomerSupportServer",
    "metro-map": "MetroMapServer",
    "news-guide": "NewsAssistantServer",
}[SAMPLE]
ServerClass = getattr(server, server_name)

if __name__ == "__main__":
    ServerClass.respond = respond
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    with config.bind_socket() as sock:
        print(f"http://127.0.0.1:{sock.getsockname()[1]}", flush=True)
        uvicorn.Server(config).run(sockets=[sock])
