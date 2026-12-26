"""Exercise the two-phase ChatKit upload flow without model calls."""

import asyncio
import base64
import unittest
from unittest.mock import patch

from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from app.attachment_store import MAX_ATTACHMENT_BYTES
from app.main import _read_upload, app, get_server
from app.server import MAX_AUDIO_BYTES, CustomerSupportServer

PNG_BASE64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYGAAAAAEAAH2FzhVAAAAAElFTkSuQmCC"
)
PNG = base64.b64decode(PNG_BASE64)
PNG_URL = f"data:image/png;base64,{PNG_BASE64}"


def create_photo(mime="image/png", size=len(PNG)):
    return {
        "type": "attachments.create",
        "params": {"name": "東京.png", "mime_type": mime, "size": size},
    }


class UploadStreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_stops_reading_at_first_excess_byte_without_content_length(self):
        async def messages():
            yield {"type": "http.request", "body": PNG, "more_body": True}
            yield {"type": "http.request", "body": b"x", "more_body": True}
            self.fail("Read past the upload limit")

        request = Request({"type": "http", "headers": []}, receive=messages().__anext__)
        with self.assertRaises(HTTPException) as error:
            await _read_upload(request, len(PNG))
        self.assertEqual(error.exception.status_code, 413)

    async def test_concurrent_uploads_share_the_descriptor_and_quota_checks(self):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://localhost"
        ) as client:
            first = (await client.post("/support/chatkit", json=create_photo())).json()
            second = (await client.post("/support/chatkit", json=create_photo())).json()
            url = first["upload_descriptor"]["url"]
            with patch("app.attachment_store.MAX_SESSION_BYTES", len(PNG)):
                responses = await asyncio.gather(
                    client.put(url, content=PNG),
                    client.post(url, files={"file": PNG}),
                )
                self.assertCountEqual([r.status_code for r in responses], [200, 409])
                other = await client.put(second["upload_descriptor"]["url"], content=PNG)
                self.assertEqual(other.status_code, 413)

    async def test_second_download_waits_for_stalled_send_and_resumes_on_disconnect(self):
        server = CustomerSupportServer()
        self.enterContext(patch.dict(app.dependency_overrides, {get_server: lambda: server}))
        uploader = server.attachment_uploader
        read = self.enterContext(patch.object(uploader, "read_file", wraps=uploader.read_file))
        sending = asyncio.Event()

        async def slow_client(scope, receive, send):
            async def stall_first_download(message):
                if scope["method"] == "GET" and message.get("body") and not sending.is_set():
                    sending.set()
                    await asyncio.Event().wait()  # Block the outer ASGI send until cancellation.
                await send(message)

            await app(scope, receive, stall_first_download)

        transport = ASGITransport(app=slow_client)
        async with AsyncClient(transport=transport, base_url="http://localhost") as client:
            photo = (await client.post("/support/chatkit", json=create_photo())).json()
            await client.post(photo["upload_descriptor"]["url"], content=PNG)
            async with asyncio.timeout(5), asyncio.TaskGroup() as tasks:
                first = tasks.create_task(client.get(photo["preview_url"]))
                await sending.wait()
                second = tasks.create_task(client.get(photo["preview_url"]))
                await asyncio.wait({second}, timeout=0.1)
                read.assert_awaited_once()
                first.cancel()
            self.assertTrue(first.cancelled())
            self.assertEqual(second.result().content, PNG)


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app, base_url="http://localhost"))

    def create(self, mime="image/png", size=len(PNG)):
        return self.client.post("/support/chatkit", json=create_photo(mime, size))

    def test_multipart_preview_and_download(self):
        attachment = self.create().json()
        url = attachment["upload_descriptor"]["url"]
        uploaded = self.client.post(url, files={"file": ("東京.png", PNG, "image/png")})
        self.assertEqual(uploaded.status_code, 200)
        self.assertEqual(uploaded.json()["preview_url"], PNG_URL)
        self.assertNotIn("metadata", uploaded.json())
        with patch("app.main._read_upload") as read:
            self.assertEqual(self.client.put(url, content=PNG).status_code, 409)
            read.assert_not_awaited()
        response = self.client.get(attachment["preview_url"])
        self.assertEqual(response.content, PNG)
        self.assertEqual(response.headers["content-type"], "image/png")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")

    def test_checks_both_descriptor_and_uploaded_bytes(self):
        self.assertEqual(self.create("image/svg+xml").status_code, 415)
        self.assertEqual(self.create(size=-1).status_code, 400)
        self.assertEqual(self.create(size=0).status_code, 400)
        self.assertEqual(self.create(size=MAX_ATTACHMENT_BYTES + 1).status_code, 413)
        url = self.create().json()["upload_descriptor"]["url"]
        self.assertEqual(self.client.post(url, content=b"<svg/>").status_code, 415)
        large = b"x" * (MAX_ATTACHMENT_BYTES + 1)
        self.assertEqual(self.client.post(url, content=large).status_code, 413)
        self.assertEqual(self.client.post(url, files={"file": large}).status_code, 413)
        self.assertEqual(self.client.put(url, content=PNG).status_code, 200)

    def test_multipart_parse_errors_allow_retry(self):
        url = self.create().json()["upload_descriptor"]["url"]
        files = [("file", PNG), ("file", PNG)]
        self.assertEqual(self.client.post(url, files=files).status_code, 400)
        # Which filenames raise UnicodeError depends on Python's codec version.
        with patch("app.main.MultiPartParser.parse", side_effect=UnicodeError):
            self.assertEqual(self.client.post(url, files={"file": PNG}).status_code, 400)
        self.assertEqual(self.client.post(url, files={"file": PNG}).status_code, 200)

    def test_session_quota_counts_uploaded_bytes_and_releases_deleted_drafts(self):
        first = self.create(size=1).json()
        second = self.create(size=1).json()
        upload = second["upload_descriptor"]["url"]
        with patch("app.attachment_store.MAX_SESSION_BYTES", 2 * len(PNG) - 1):
            self.assertEqual(
                self.client.post(first["upload_descriptor"]["url"], content=PNG).status_code, 200
            )
            self.assertEqual(self.client.post(upload, content=PNG).status_code, 413)
            self.assertEqual(self.client.post(upload, files={"file": PNG}).status_code, 413)
            self.assertEqual(self.client.get(first["preview_url"]).content, PNG)
            delete = {"type": "attachments.delete", "params": {"attachment_id": first["id"]}}
            self.assertEqual(self.client.post("/support/chatkit", json=delete).status_code, 200)
            self.assertEqual(self.client.post(upload, content=PNG).status_code, 200)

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

        images = []

        async def offline(server, thread, input_user_message, context):
            for photo in input_user_message.attachments:
                image = await server.thread_item_converter.attachment_to_message_content(photo)
                images.append(image["image_url"])
            if False:
                yield

        with patch.object(CustomerSupportServer, "respond", offline):
            self.assertEqual(self.client.post(path, json=create).status_code, 200)
            self.assertEqual(images, [PNG_URL])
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

    def test_rejects_malformed_and_oversized_audio_before_transcription(self):
        oversized = base64.b64encode(b"x" * (MAX_AUDIO_BYTES + 1)).decode()
        for audio, status in (("???YQ==", 400), (oversized, 413)):
            with self.subTest(status=status), patch("app.server.AsyncOpenAI") as client:
                response = self.client.post(
                    "/support/chatkit",
                    json={
                        "type": "input.transcribe",
                        "params": {"audio_base64": audio, "mime_type": "audio/mp4"},
                    },
                )
                self.assertEqual(response.status_code, status)
                client.assert_not_called()
