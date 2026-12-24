"""Run the same HTTP contract against each demo, without making model calls."""

import json
import unittest
from time import monotonic
from unittest.mock import patch

from browser_server import SAMPLE, ServerClass, app, respond
from chatkit_sample import sessions
from fastapi.testclient import TestClient
from starlette.requests import ClientDisconnect

ENDPOINT = "/support/chatkit" if SAMPLE == "customer-support" else "/chatkit"
MESSAGE = {
    "content": [{"type": "input_text", "text": "Synthetic question"}],
    "attachments": [],
    "inference_options": {},
}


def post(client, operation, **params):
    return client.post(ENDPOINT, json={"type": operation, "params": params})


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.owner = self.enterContext(TestClient(app, base_url="http://localhost"))
        self.visitor = self.enterContext(TestClient(app, base_url="http://localhost"))
        self.enterContext(patch.object(ServerClass, "respond", respond))

    def create(self, client):
        response = post(client, "threads.create", input=MESSAGE)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("Synthetic reply", response.text)
        event = json.loads(response.text.splitlines()[0].removeprefix("data: "))
        return event["thread"]["id"]

    def test_thread_operations(self):
        thread_id = self.create(self.owner)
        other_id = self.create(self.visitor)
        target = {"thread_id": thread_id}
        result = post(self.owner, "items.list", **target)
        item = result.json()["data"][0]["id"]
        self.assertEqual(
            [t["id"] for t in post(self.visitor, "threads.list").json()["data"]], [other_id]
        )
        action = {"type": "test", "payload": {}}
        for operation, params in (
            ("threads.get_by_id", {}),
            ("threads.update", {"title": "Changed"}),
            ("items.list", {}),
            ("items.feedback", {"item_ids": [item], "kind": "positive"}),
            ("threads.add_user_message", {"input": MESSAGE}),
            ("threads.add_client_tool_output", {"result": {}}),
            ("threads.add_structured_input", {"item_id": item, "input": {}}),
            ("threads.retry_after_item", {"item_id": item}),
            ("threads.custom_action", {"action": action}),
            ("threads.custom_action", {"item_id": item, "action": action}),
            ("threads.sync_custom_action", {"item_id": item, "action": action}),
            ("threads.delete", {}),
        ):
            with self.subTest(operation=operation):
                denied = post(self.visitor, operation, **target, **params)
                self.assertEqual(denied.status_code, 404, denied.text)
                self.assertEqual(denied.json(), {"detail": "Not found"})

        for operation, params in (
            ("threads.list", {"after": thread_id}),
            ("items.list", {"thread_id": other_id, "after": item}),
            ("threads.custom_action", {"thread_id": other_id, "item_id": item, "action": action}),
            ("threads.retry_after_item", {"thread_id": other_id, "item_id": item}),
            ("items.feedback", {"thread_id": other_id, "item_ids": [item], "kind": "negative"}),
        ):
            with self.subTest(operation=operation):
                self.assertEqual(post(self.visitor, operation, **params).status_code, 404)

        # The owner retains the unchanged conversation and can still edit and delete it.
        thread = post(self.owner, "threads.get_by_id", **target).json()
        self.assertIsNone(thread.get("title"))
        self.assertEqual(len(thread["items"]["data"]), 2)
        updated = post(self.owner, "threads.update", **target, title="Owner")
        self.assertEqual(updated.json()["title"], "Owner")
        self.assertIn(
            "Synthetic reply",
            post(self.owner, "threads.add_user_message", **target, input=MESSAGE).text,
        )
        self.assertEqual(post(self.owner, "threads.delete", **target).status_code, 200)
        self.assertEqual(post(self.owner, "threads.get_by_id", **target).status_code, 404)
        self.assertEqual(post(self.owner, "threads.list").json()["data"], [])

    def test_related_data(self):
        thread_id = self.create(self.owner)
        if SAMPLE == "metro-map":
            response = self.owner.post(
                "/map/stations", json={"name": "Sample Stop", "lineId": "blue"}
            )
            self.assertEqual(response.status_code, 200)
            self.assertIn("Sample Stop", self.owner.get("/map").text)
            self.assertNotIn("Sample Stop", self.visitor.get("/map").text)
        elif SAMPLE == "news-guide":
            self.assertEqual(
                self.owner.get("/articles/featured").json(),
                self.visitor.get("/articles/featured").json(),
            )
        else:
            url = (
                f"/cats/{thread_id}"
                if SAMPLE == "cat-lounge"
                else f"/support/customer?thread_id={thread_id}"
            )
            self.assertEqual(self.owner.get(url).status_code, 200)
            self.assertEqual(self.visitor.get(url).status_code, 404)
            post(self.owner, "threads.delete", thread_id=thread_id)
            self.assertEqual(self.owner.get(url).status_code, 404)

    def test_cookie_rotation_and_expiry(self):
        response = post(self.owner, "threads.list")
        name, token = next(iter(response.cookies.items()))
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("SameSite=strict", response.headers["set-cookie"])
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.visitor.cookies.set(name, "unrecognized")
        fresh = post(self.visitor, "threads.list")
        self.assertNotIn(fresh.cookies[name], ["unrecognized", token])
        thread_id = self.create(self.owner)
        with patch.object(
            sessions, "monotonic", return_value=monotonic() + sessions.IDLE_SECONDS + 1
        ):
            self.assertEqual(
                post(self.owner, "threads.get_by_id", thread_id=thread_id).status_code, 404
            )
        self.assertNotEqual(post(self.owner, "threads.list").cookies[name], token)
        with TestClient(app, base_url="https://localhost") as secure:
            self.assertIn("Secure", post(secure, "threads.list").headers["set-cookie"])

    def test_reject_invalid_requests_before_setting_cookies(self):
        for headers in (
            {"Origin": "https://example.org"},
            {"Origin": "http://localhost:9090"},
            {"Origin": "null"},
            {"Sec-Fetch-Site": "cross-site"},
            {"Sec-Fetch-Site": "same-site"},
            {"Host": "untrusted.example"},
            {"Host": "localhost:99999"},
        ):
            with self.subTest(headers=headers):
                response = self.owner.post(
                    ENDPOINT, headers=headers, json={"type": "threads.list", "params": {}}
                )
                self.assertEqual(response.status_code, 403)
                self.assertNotIn("access-control-allow-origin", response.headers)
        self.assertEqual(self.owner.post(ENDPOINT, content=b"{").status_code, 400)
        self.assertEqual(post(self.owner, "threads.list", limit=-1).status_code, 400)
        self.assertFalse(self.owner.cookies)

    def test_session_limit_preserves_existing_conversations(self):
        thread_id = self.create(self.owner)
        with patch.object(sessions, "MAX_SESSIONS", 1):
            self.assertEqual(post(self.visitor, "threads.list").status_code, 503)
            self.assertEqual(
                post(self.owner, "threads.get_by_id", thread_id=thread_id).status_code, 200
            )

    def test_interrupted_first_request_releases_reservation(self):
        # Expire other test sessions before imposing a one-session capacity.
        self.enterContext(
            patch.object(
                sessions, "monotonic", return_value=monotonic() + sessions.IDLE_SECONDS + 1
            )
        )
        self.enterContext(patch.object(sessions, "MAX_SESSIONS", 1))
        with patch("chatkit_sample.http.read_body", side_effect=ClientDisconnect):
            with self.assertRaises(ClientDisconnect):
                post(self.owner, "threads.list")
        self.assertFalse(self.owner.cookies)
        # A fresh request can still take the last slot.
        self.assertEqual(post(self.owner, "threads.list").status_code, 200)
