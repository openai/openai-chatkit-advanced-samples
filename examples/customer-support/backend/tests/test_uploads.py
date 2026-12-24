"""Exercise the two-phase ChatKit upload flow without model calls."""

import base64
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.attachment_store import MAX_ATTACHMENT_BYTES
from app.main import app

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYGAAAAAEAAH2FzhVAAAAAElFTkSuQmCC"
)


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app, base_url="http://localhost"))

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

    def test_mismatched_format_and_corrupt_pixels(self):
        jpeg = self.create("image/jpeg").json()["upload_descriptor"]["url"]
        self.assertEqual(self.client.post(jpeg, content=PNG).status_code, 415)
        broken = PNG.replace(b"IDAT", b"JUNK")
        png = self.create().json()["upload_descriptor"]["url"]
        self.assertEqual(self.client.post(png, content=broken).status_code, 415)
        self.assertEqual(self.client.post(png, content=PNG).status_code, 200)

    def test_animated_png_is_not_a_still_photo(self):
        # A 1x1 red and blue animation, readable as a still PNG by many decoders.
        animated = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAACGFjVEwAAAACAAAAAPONk3AAAAAaZmNU"
            "TAAAAAAAAAABAAAAAQAAAAAAAAAAAAEACgAAWn8w0AAAAAxJREFUeJxj+M/AAAADAQEAyf6S7wAAABpm"
            "Y1RMAAAAAQAAAAEAAAABAAAAAAAAAAAAAQAKAADBDNoEAAAAEGZkQVQAAAACeJxjYGD4DwABAwEAaL/t"
            "9AAAAABJRU5ErkJggg=="
        )
        url = self.create(size=len(animated)).json()["upload_descriptor"]["url"]
        self.assertEqual(self.client.post(url, content=animated).status_code, 415)

    def test_unrelated_origin_has_no_access(self):
        response = self.client.get("/support/customer", headers={"Origin": "https://example.org"})
        self.assertNotIn("access-control-allow-origin", response.headers)

    def test_two_clients_and_attachment_lifetime(self):
        from app.server import CustomerSupportServer

        visitor = self.enterContext(TestClient(app, base_url="http://localhost"))
        attachment = self.create().json()
        upload = attachment["upload_descriptor"]["url"]
        content = attachment["preview_url"]
        delete = {"type": "attachments.delete", "params": {"attachment_id": attachment["id"]}}
        message = {
            "content": [{"type": "input_text", "text": "Synthetic photo"}],
            "attachments": [attachment["id"]],
            "inference_options": {},
        }
        create = {"type": "threads.create", "params": {"input": message}}
        path = "/support/chatkit"
        for method in (visitor.post, visitor.put):
            self.assertEqual(method(upload, content=PNG).status_code, 404)
        self.assertEqual(self.client.post(path, json=create).status_code, 404)
        self.assertEqual(self.client.post(upload, content=PNG[:32]).status_code, 415)
        self.assertEqual(self.client.post(upload, content=PNG).status_code, 200)
        self.assertEqual(visitor.get(content).status_code, 404)
        self.assertEqual(visitor.post(path, json=delete).status_code, 404)
        self.assertEqual(visitor.post(path, json=create).status_code, 404)
        listing = {"type": "threads.list", "params": {}}
        self.assertEqual(visitor.post(path, json=listing).json()["data"], [])
        self.assertEqual(self.client.post(path, json=listing).json()["data"], [])

        async def offline(*args, **kwargs):
            if False:
                yield

        with patch.object(CustomerSupportServer, "respond", offline):
            self.assertEqual(self.client.post(path, json=create).status_code, 200)
            visitor_create = {
                "type": "threads.create",
                "params": {"input": {**message, "attachments": []}},
            }
            self.assertEqual(visitor.post(path, json=visitor_create).status_code, 200)
            other = visitor.post(path, json=listing).json()["data"][0]["id"]
            add = {
                "type": "threads.add_user_message",
                "params": {"input": message, "thread_id": other},
            }
            self.assertEqual(visitor.post(path, json=add).status_code, 404)
            self.assertEqual(self.client.post(path, json=create).status_code, 404)

        self.assertEqual(self.client.post(path, json=delete).status_code, 409)
        self.assertEqual(self.client.get(content).content, PNG)
        thread = self.client.post(path, json=listing).json()["data"][0]["id"]
        remove = {"type": "threads.delete", "params": {"thread_id": thread}}
        self.assertEqual(self.client.post(path, json=remove).status_code, 200)
        self.assertEqual(self.client.get(content).status_code, 404)
        self.assertEqual(self.client.post(path, json=delete).status_code, 404)

    def test_remove_unattached_photo(self):
        attachment = self.create().json()
        url = attachment["upload_descriptor"]["url"]
        self.assertEqual(self.client.post(url, content=PNG).status_code, 200)
        delete = {"type": "attachments.delete", "params": {"attachment_id": attachment["id"]}}
        self.assertEqual(self.client.post("/support/chatkit", json=delete).status_code, 200)
        self.assertEqual(self.client.get(attachment["preview_url"]).status_code, 404)

    def test_malformed_audio(self):
        with patch("app.server.AsyncOpenAI") as client:
            response = self.client.post(
                "/support/chatkit",
                json={
                    "type": "input.transcribe",
                    "params": {"audio_base64": "???YQ==", "mime_type": "audio/mp4"},
                },
            )
            self.assertEqual(response.status_code, 400)
            client.assert_not_called()
