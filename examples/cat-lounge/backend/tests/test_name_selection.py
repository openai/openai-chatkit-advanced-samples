from datetime import UTC, datetime
from unittest import IsolatedAsyncioTestCase

from chatkit.types import Action, ClientEffectEvent, HiddenContextItem, ThreadMetadata, WidgetItem

from app.server import CatAssistantServer
from app.widgets.name_suggestions_widget import CatNameSuggestion, build_name_suggestions_widget


class NameSelectionTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.server = CatAssistantServer()
        now = datetime.now(UTC)
        self.thread = ThreadMetadata(id="thread-a", created_at=now)
        self.widget = build_name_suggestions_widget(
            [CatNameSuggestion(name="Miso"), CatNameSuggestion(name="Mochi")]
        )
        self.sender = WidgetItem(
            id="names", thread_id=self.thread.id, created_at=now, widget=self.widget
        )

    def select(self, index=0):
        choice = self.widget.children[index].onClickAction
        action = Action(type=choice["type"], payload=choice["payload"])
        return self.server.action(self.thread, action, self.sender, {})

    async def test_selection_streams_the_saved_cat_once(self):
        self.assertEqual(self.widget.children[0].onClickAction["handler"], "server")
        self.assertEqual(self.widget.children[-1].children[0].onClickAction["handler"], "client")
        (effect,) = [e async for e in self.select() if isinstance(e, ClientEffectEvent)]
        saved = await self.server.cat_store.load(self.thread.id)
        self.assertEqual(saved.name, "Miso")
        self.assertEqual(effect.name, "update_cat_status")
        self.assertEqual(effect.data["state"], saved.to_payload(self.thread.id))
        self.assertEqual(effect.data["flash"], "Now called Miso")
        self.assertEqual([e async for e in self.select() if isinstance(e, ClientEffectEvent)], [])

    async def test_disconnect_after_first_event_keeps_name_title_and_context(self):
        stream = self.select()
        await anext(stream)
        await stream.aclose()
        self.assertEqual((await self.server.cat_store.load(self.thread.id)).name, "Miso")
        thread = await self.server.store.load_thread(self.thread.id, {})
        self.assertEqual(thread.title, "Miso’s Lounge")
        items = await self.server.store.load_thread_items(thread.id, None, 20, "asc", {})
        (hidden,) = [item for item in items.data if isinstance(item, HiddenContextItem)]
        self.assertEqual(hidden.content, "<CAT_NAME_SELECTED>Miso</CAT_NAME_SELECTED>")

    async def test_another_choice_cannot_rename_the_cat_while_streaming(self):
        first = self.select(0)
        await anext(first)
        other = [event async for event in self.select(1)]
        self.assertFalse(any(isinstance(e, ClientEffectEvent) for e in other))
        await first.aclose()
        self.assertEqual((await self.server.cat_store.load(self.thread.id)).name, "Miso")
        self.assertEqual(self.thread.title, "Miso’s Lounge")
