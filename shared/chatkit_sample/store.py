"""One private store per demo session. No IDs are looked up in a global store."""

from collections.abc import Callable
from secrets import token_urlsafe
from typing import TypeVar

from chatkit.store import NotFoundError, Store, StoreItemType
from chatkit.types import Attachment, Page, ThreadItem, ThreadMetadata

Context = TypeVar("Context")
Row = TypeVar("Row", bound=ThreadMetadata | ThreadItem)


class MemoryStore(Store[Context]):
    def __init__(self) -> None:
        self.threads: dict[str, ThreadMetadata] = {}
        self.items: dict[str, list[ThreadItem]] = {}
        self.attachments: dict[str, Attachment] = {}
        self.files: dict[str, bytes] = {}
        self.on_delete: Callable[[str], None] | None = None

    def generate_thread_id(self, context: Context) -> str:
        return f"thr_{token_urlsafe(16)}"

    def generate_item_id(
        self, item_type: StoreItemType, thread: ThreadMetadata, context: Context
    ) -> str:
        return f"{item_type}_{token_urlsafe(16)}"

    async def load_thread(self, thread_id: str, context: Context) -> ThreadMetadata:
        if thread_id not in self.threads:
            raise NotFoundError()
        return self.threads[thread_id]

    async def save_thread(self, thread: ThreadMetadata, context: Context) -> None:
        # ChatKit can pass a full Thread. Items are loaded separately.
        self.threads[thread.id] = ThreadMetadata(**thread.model_dump(exclude={"items"}))
        self.items.setdefault(thread.id, [])

    async def load_threads(
        self, limit: int, after: str | None, order: str, context: Context
    ) -> Page[ThreadMetadata]:
        return _page(list(self.threads.values()), after, limit, order)

    async def load_thread_items(
        self, thread_id: str, after: str | None, limit: int, order: str, context: Context
    ) -> Page[ThreadItem]:
        await self.load_thread(thread_id, context)
        return _page(self.items[thread_id], after, limit, order)

    async def add_thread_item(self, thread_id: str, item: ThreadItem, context: Context) -> None:
        await self.load_thread(thread_id, context)
        if item.thread_id != thread_id:
            raise NotFoundError()
        self.items[thread_id].append(item)

    async def save_item(self, thread_id: str, item: ThreadItem, context: Context) -> None:
        existing = await self.load_item(thread_id, item.id, context)
        if item.thread_id != thread_id:
            raise NotFoundError()
        items = self.items[thread_id]
        items[items.index(existing)] = item

    async def load_item(self, thread_id: str, item_id: str, context: Context) -> ThreadItem:
        for item in self.items.get(thread_id, []):
            if item.id == item_id:
                return item
        raise NotFoundError()

    async def delete_thread(self, thread_id: str, context: Context) -> None:
        await self.load_thread(thread_id, context)
        for attachment in list(self.attachments.values()):
            if attachment.thread_id == thread_id:
                await self.delete_attachment(attachment.id, context)
        del self.items[thread_id]
        del self.threads[thread_id]
        if self.on_delete:
            self.on_delete(thread_id)

    async def delete_thread_item(self, thread_id: str, item_id: str, context: Context) -> None:
        item = await self.load_item(thread_id, item_id, context)
        self.items[thread_id].remove(item)

    async def save_attachment(self, attachment: Attachment, context: Context) -> None:
        if attachment.thread_id is not None:
            await self.load_thread(attachment.thread_id, context)
            old = await self.load_attachment(attachment.id, context)
            if old.thread_id not in (None, attachment.thread_id):
                raise NotFoundError()
        self.attachments[attachment.id] = attachment

    async def load_attachment(self, attachment_id: str, context: Context) -> Attachment:
        if attachment_id not in self.attachments:
            raise NotFoundError()
        return self.attachments[attachment_id]

    async def delete_attachment(self, attachment_id: str, context: Context) -> None:
        await self.load_attachment(attachment_id, context)
        self.files.pop(attachment_id, None)
        del self.attachments[attachment_id]


def _page(rows: list[Row], after: str | None, limit: int, order: str) -> Page[Row]:
    rows = sorted(rows, key=lambda row: row.created_at.timestamp(), reverse=order == "desc")
    start = 0
    if after is not None:
        for index, row in enumerate(rows):
            if row.id == after:
                start = index + 1
                break
        else:
            raise NotFoundError()
    data = rows[start : start + limit]
    more = start + limit < len(rows)
    return Page(data=data, has_more=more, after=data[-1].id if more and data else None)
