"""Exercise each real server and ChatKit stream converter with offline agent runs."""

import asyncio
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from agents import Runner
from anyio import create_task_group
from browser_server import SAMPLE, ServerClass, server
from chatkit.errors import StreamError
from chatkit.types import (
    AudioInput,
    InferenceOptions,
    ThreadMetadata,
    UserMessageItem,
    UserMessageTagContent,
    UserMessageTextContent,
)
from fastapi import HTTPException
from openai import OpenAIError


class StreamTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = ServerClass()
        now = datetime.now(UTC)
        self.thread = ThreadMetadata(id="thread", created_at=now)
        message = UserMessageItem(
            id="item",
            thread_id=self.thread.id,
            created_at=now,
            content=[UserMessageTextContent(text="A synthetic question")],
            inference_options=InferenceOptions(),
        )
        await self.server.store.save_thread(self.thread, {})
        await self.server.store.add_thread_item(self.thread.id, message, {})
        self.stream = self.server.respond(self.thread, message, {})
        self.run = self.enterContext(patch.object(Runner, "run_streamed"))
        self.title = self.enterContext(patch.object(Runner, "run"))
        self.title.return_value = SimpleNamespace(final_output="a short synthetic title!")
        self.wait_for_cancel = False
        self.fail_run = False
        self.started = asyncio.Event()
        self.cancelled = asyncio.Event()
        self.run.return_value.cancel.side_effect = self.cancelled.set
        self.run.return_value.stream_events = self.events

    async def events(self):
        self.started.set()
        if self.wait_for_cancel:
            await self.cancelled.wait()
            return
        if self.fail_run:
            raise OpenAIError("sensitive upstream detail")
        yield SimpleNamespace(
            type="raw_response_event",
            data=SimpleNamespace(
                type="response.output_text.delta",
                item_id="reply",
                content_index=0,
                delta="OK",
            ),
        )

    async def test_tag_conversion_uses_typed_fields(self):
        tag = UserMessageTagContent(
            id="author:synthetic",
            text="A synthetic reference",
            data={"type": "author", "author_id": ["untrusted"], "station_id": {"untrusted": 1}},
        )
        content = await self.server.thread_item_converter.tag_to_message_content(tag)
        self.assertIn(tag.text, content["text"])
        self.assertNotIn("untrusted", content["text"])
        if SAMPLE in {"cat-lounge", "customer-support"}:
            self.assertEqual(content["text"], tag.text)

    async def test_complete_reply(self):
        events = [event async for event in self.stream]
        self.assertEqual(events[0].update.delta, "OK")
        self.assertFalse(self.cancelled.is_set())
        config = self.run.call_args.kwargs["run_config"]
        self.assertTrue(config["tracing_disabled"])
        self.assertFalse(config["model_settings"].store)
        if SAMPLE == "cat-lounge":
            self.title.assert_not_awaited()
        else:
            self.assertEqual(self.thread.title, "A short synthetic title")
            self.assertEqual(self.title.await_args.kwargs["input"], "A synthetic question")

    async def test_close_after_first_event_stops_reply_and_title(self):
        async def generate_title(*args, **kwargs):
            await asyncio.Event().wait()

        self.title.side_effect = generate_title
        before = asyncio.all_tasks()
        await anext(self.stream)
        await self.stream.aclose()
        await asyncio.sleep(0)  # Let the ChatKit reader process its cancellation.
        self.assertTrue(self.cancelled.is_set())
        self.assertIsNone(self.thread.title)
        self.assertFalse(asyncio.all_tasks() - before)

    async def test_disconnect_while_waiting_for_first_event(self):
        self.wait_for_cancel = True
        before = asyncio.all_tasks()

        async def read():
            await anext(self.stream)

        async with asyncio.timeout(3), create_task_group() as tasks:
            tasks.start_soon(read)
            await self.started.wait()
            tasks.cancel_scope.cancel()  # Starlette's disconnect path.
        self.assertTrue(self.cancelled.is_set())
        self.assertFalse(asyncio.all_tasks() - before)

    async def test_failed_run_cleans_up(self):
        self.fail_run = True
        before = asyncio.all_tasks()
        with (
            self.assertLogs("chatkit_sample.stream") as logs,
            self.assertRaises(StreamError),
        ):
            await anext(self.stream)
        self.assertNotIn("sensitive upstream detail", str(logs.output))
        await asyncio.sleep(0)
        self.assertTrue(self.cancelled.is_set())
        self.assertFalse(asyncio.all_tasks() - before)

    @unittest.skipUnless(SAMPLE == "customer-support", "Customer Support has traveler profiles")
    async def test_server_instances_have_independent_profile_state(self):
        other = server.CustomerSupportServer()
        self.server.agent_state.add_bag(self.thread.id)
        self.assertEqual(other.agent_state.get_profile(self.thread.id).bags_checked, 0)
        await self.server.store.delete_thread(self.thread.id, {})
        self.assertEqual(self.server.agent_state.get_profile(self.thread.id).bags_checked, 0)

    @unittest.skipUnless(SAMPLE == "customer-support", "Customer Support supports dictation")
    async def test_dictation_is_bounded_and_closes_client(self):
        with patch.object(server, "AsyncOpenAI") as client:
            with self.assertRaises(HTTPException) as error:
                await self.server.transcribe(
                    AudioInput(mime_type="audio/webm", data=b"x" * (server.MAX_AUDIO_BYTES + 1)),
                    {},
                )
            self.assertEqual(error.exception.status_code, 413)
            client.assert_not_called()
            create = AsyncMock(return_value=SimpleNamespace(text="Synthetic transcript"))
            client.return_value.__aenter__.return_value.audio.transcriptions.create = create
            transcription = await self.server.transcribe(
                AudioInput(mime_type="audio/webm;codecs=opus", data=b"synthetic"), {}
            )
            self.assertEqual(transcription.text, "Synthetic transcript")
            client.return_value.__aexit__.assert_awaited_once()
