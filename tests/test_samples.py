"""Run from each example's backend with python -m unittest discover -s ../../../tests."""

import os
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from chatkit.types import ThreadMetadata
from fastapi.testclient import TestClient

# Customer Support constructs a transcription client on import. Never use real credentials.
os.environ["OPENAI_API_KEY"] = "offline-test"
os.environ["OPENAI_AGENTS_DISABLE_TRACING"] = "1"

from app.main import app
from app.memory_store import MemoryStore

SAMPLE = Path.cwd().parent.name


class StoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_page_across_local_and_timezone_aware_timestamps(self):
        store = MemoryStore()
        now = datetime.now(UTC)
        local = now.astimezone().replace(tzinfo=None)
        await store.save_thread(ThreadMetadata(id="older", created_at=local), {})
        await store.save_thread(
            ThreadMetadata(id="newer", created_at=now + timedelta(minutes=1)), {}
        )
        first = await store.load_threads(1, None, "desc", {})
        second = await store.load_threads(1, first.after, "desc", {})
        self.assertEqual([first.data[0].id, second.data[0].id], ["newer", "older"])


class SampleTests(unittest.TestCase):
    def test_list_threads(self):
        endpoint = "/support/chatkit" if SAMPLE == "customer-support" else "/chatkit"
        with TestClient(app) as client:
            response = client.post(endpoint, json={"type": "threads.list", "params": {}})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["data"], [])

    def test_sample_data(self):
        with TestClient(app) as client:
            match SAMPLE:
                case "cat-lounge":
                    cat = client.get("/cats/test-thread").json()["cat"]
                    self.assertEqual(cat["threadId"], "test-thread")
                case "customer-support":
                    customer = client.get("/support/customer").json()["customer"]
                    self.assertTrue(customer["customer_id"])
                case "metro-map":
                    network = client.get("/map").json()["map"]
                    self.assertTrue(network["stations"])
                    self.assertTrue(network["lines"])
                case "news-guide":
                    articles = client.get("/articles/featured").json()["articles"]
                    self.assertTrue(articles)
                    article = client.get(f"/articles/{articles[0]['id']}").json()["article"]
                    self.assertEqual(article["title"], articles[0]["title"])
                case _:
                    self.fail(f"Unknown sample {SAMPLE}")
