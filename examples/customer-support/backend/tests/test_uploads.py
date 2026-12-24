"""Exercise the two-phase ChatKit upload flow without model calls."""

import base64
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.attachment_store import MAX_ATTACHMENT_BYTES

with patch.dict(os.environ, {"OPENAI_API_KEY": "offline-test"}):
    from app.main import app

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/aX0AAAAASUVORK5CYII="
)


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))

    def create(self, mime="image/png", size=len(PNG)):
        return self.client.post(
            "/support/chatkit",
            json={
                "type": "attachments.create",
                "params": {"name": "東京.png", "mime_type": mime, "size": size},
            },
        )

    def test_multipart_preview_and_download(self):
        attachment = self.create().json()
        url = attachment["upload_descriptor"]["url"]
        uploaded = self.client.post(url, files={"file": ("東京.png", PNG, "image/png")})
        self.assertEqual(uploaded.status_code, 200)
        self.assertTrue(uploaded.json()["preview_url"].startswith("data:image/png;base64,"))
        self.assertEqual(self.client.put(url, content=PNG).status_code, 409)
        response = self.client.get(attachment["preview_url"])
        self.assertEqual(response.content, PNG)
        self.assertEqual(response.headers["content-type"], "image/png")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")

    def test_checks_both_descriptor_and_uploaded_bytes(self):
        self.assertEqual(self.create("image/svg+xml").status_code, 415)
        self.assertEqual(self.create(size=MAX_ATTACHMENT_BYTES + 1).status_code, 413)
        url = self.create().json()["upload_descriptor"]["url"]
        self.assertEqual(self.client.post(url, content=b"<svg/>").status_code, 415)
        large = b"x" * (MAX_ATTACHMENT_BYTES + 1)
        self.assertEqual(self.client.post(url, content=large).status_code, 413)
        self.assertEqual(self.client.post(url, files={"file": large}).status_code, 413)
        self.assertEqual(self.client.put(url, content=PNG).status_code, 200)

    def test_unrelated_origin_has_no_access(self):
        response = self.client.get("/support/customer", headers={"Origin": "https://example.org"})
        self.assertNotIn("access-control-allow-origin", response.headers)
