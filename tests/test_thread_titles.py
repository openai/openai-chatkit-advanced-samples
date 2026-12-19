"""Run from each backend that generates titles with `uv run python -m unittest discover -s ../../../tests`."""

import os
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock, patch

import httpx
from chatkit.types import ThreadMetadata, UserMessageItem
from openai import NotFoundError


async def reply(*args, **kwargs):
    yield "answer"


class ThreadTitles(unittest.IsolatedAsyncioTestCase):
    async def check_reply(self, model, title=None, error=None):
        with patch.dict(os.environ, OPENAI_API_KEY="offline", CHATKIT_TITLE_MODEL=model):
            from app import server

            app = server.create_chatkit_server()
        now = datetime.now(timezone.utc)
        thread = ThreadMetadata(id="t", created_at=now, title=title)
        item = UserMessageItem(
            id="i",
            thread_id=thread.id,
            created_at=now,
            content=[{"type": "input_text", "text": "A question"}],
            inference_options={},
        )
        app.store.load_thread_items = AsyncMock(return_value=Mock(data=[item]))
        app.store.save_thread = AsyncMock()
        with (
            patch.object(server, "stream_agent_response", reply),
            patch.object(server.Runner, "run_streamed"),
            patch.object(
                server.Runner,
                "run",
                return_value=Mock(final_output="new topic."),
                side_effect=error,
            ) as generate,
        ):
            events = [event async for event in app.respond(thread, item, {})]
        self.assertEqual(events, ["answer"])
        if model.strip() and title is None:
            generate.assert_awaited_once()
            self.assertEqual(generate.await_args.args[0].model, model)
        else:
            generate.assert_not_awaited()
        return thread.title

    async def test_requires_an_explicit_model_and_keeps_existing_titles(self):
        self.assertIsNone(await self.check_reply(" "))
        self.assertEqual(await self.check_reply("chosen", "Existing"), "Existing")
        self.assertEqual(await self.check_reply("chosen"), "New topic")

    async def test_title_model_404_preserves_the_main_reply(self):
        response = httpx.Response(404, request=httpx.Request("POST", "/v1/responses"))
        missing = NotFoundError("Missing", response=response, body={"code": "model_not_found"})
        with self.assertLogs(level="WARNING") as log:
            self.assertIsNone(await self.check_reply("chosen", error=missing))
        self.assertIn("CHATKIT_TITLE_MODEL", log.output[0])

        unrelated = NotFoundError("Missing", response=response, body={"code": "not_found"})
        with self.assertRaises(NotFoundError):
            await self.check_reply("chosen", error=unrelated)
