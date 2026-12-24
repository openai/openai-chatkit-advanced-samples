from datetime import datetime, timezone
from unittest import IsolatedAsyncioTestCase

from chatkit.types import Action, ClientEffectEvent, ThreadMetadata, WidgetItem

from app.server import CatAssistantServer
from app.widgets.name_suggestions_widget import CatNameSuggestion, build_name_suggestions_widget


class NameSelectionTest(IsolatedAsyncioTestCase):
    async def test_selection_streams_the_saved_cat_once(self):
        server = CatAssistantServer()
        now = datetime.now(timezone.utc)
        thread = ThreadMetadata(id="thread-a", created_at=now)
        widget = build_name_suggestions_widget([CatNameSuggestion(name="Miso")])
        sender = WidgetItem(id="names", thread_id=thread.id, created_at=now, widget=widget)
        choice = widget.children[0].onClickAction
        self.assertEqual(choice["handler"], "server")
        self.assertEqual(widget.children[-1].children[0].onClickAction["handler"], "client")
        action = Action(type=choice["type"], payload=choice["payload"])

        async def select():
            return [
                event
                async for event in server.action(thread, action, sender, {})
                if isinstance(event, ClientEffectEvent)
            ]

        (effect,) = await select()
        saved = await server.cat_store.load(thread.id)
        self.assertEqual(saved.name, "Miso")
        self.assertEqual(effect.name, "update_cat_status")
        self.assertEqual(effect.data["state"], saved.to_payload(thread.id))
        self.assertEqual(effect.data["flash"], "Now called Miso")
        self.assertEqual(await select(), [])
