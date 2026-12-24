"""Exercise the reference map, manual edits and route annotations offline."""

import json
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, patch

from agents.tool_context import ToolContext
from chatkit.types import ThreadMetadata, WidgetItem
from fastapi.testclient import TestClient

from app.agents.metro_map_agent import MetroAgentContext, plan_route
from app.main import app, get_chatkit_server
from app.request_context import RequestContext
from app.server import MetroMapServer
from app.widgets.line_select_widget import build_line_select_widget


class StationTests(unittest.TestCase):
    def test_manual_edits_keep_other_additions(self):
        server = MetroMapServer()
        with patch.dict(app.dependency_overrides, {get_chatkit_server: lambda: server}):
            with TestClient(app, base_url="http://localhost") as client:
                snapshot = client.get("/map").json()
                server.metro_map_store.add_station("Carina", "orange")
                self.assertEqual(client.post("/map", json=snapshot).status_code, 405)
                for name, expected in ((" Aurora ", "aurora"), ("Aurora", "aurora-2")):
                    response = client.post("/map/stations", json={"name": name, "lineId": "blue"})
                    self.assertEqual(response.json()["stationId"], expected)
                saved = client.get("/map").json()
                ids = [s["id"] for s in saved["map"]["stations"]]
                self.assertEqual(ids[-3:], ["carina", "aurora", "aurora-2"])
                for name, line in ((" ", "blue"), ("Orion", "unknown")):
                    response = client.post("/map/stations", json={"name": name, "lineId": line})
                    self.assertEqual(response.status_code, 400)
                self.assertEqual(client.get("/map").json(), saved)


class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_placement_belongs_to_the_thread_that_chose_the_line(self):
        server = MetroMapServer()
        thread = ThreadMetadata(id="placement", created_at=datetime.now())
        context = RequestContext()
        widget = build_line_select_widget(server.metro_map_store.list_lines())
        card = WidgetItem(id="lines", thread_id=thread.id, widget=widget, created_at=datetime.now())
        await server.store.save_thread(thread, context)
        await server.store.add_thread_item(
            thread.id, WidgetItem.model_validate_json(card.model_dump_json()), context
        )
        params = {
            "thread_id": thread.id,
            "item_id": card.id,
            "action": widget.model_dump()["children"][0]["onClickAction"],
        }
        request = json.dumps({"type": "threads.custom_action", "params": params})
        for expected in (1, 0):
            result = await server.process(request, context)
            body = b"".join([chunk async for chunk in result])
            self.assertEqual(body.count(b"location_select_mode"), expected)
            if expected:
                self.assertIn(b'"threadId":"placement"', body)

    async def test_only_connected_stations_become_sources(self):
        server = MetroMapServer()
        context = MetroAgentContext(
            thread=ThreadMetadata(id="route", created_at=datetime.now()),
            store=server.store,
            request_context=RequestContext(),
            metro=server.metro_map_store,
        )
        valid = ["cinderia", "vega-reach", "orionis-gate", "sagan-halo", "lyra-verge"]
        for route in (valid, [], ["missing", "vega-reach"], ["cinderia", "lyra-verge"]):
            args = json.dumps({"route": route, "message": "Travel from Cinderia to Lyra Verge."})
            tool = ToolContext(
                context=context, tool_name=plan_route.name, tool_call_id="test", tool_arguments=args
            )
            with patch.object(MetroAgentContext, "stream", new_callable=AsyncMock) as stream:
                await plan_route.on_invoke_tool(tool, args)
                stream.assert_awaited_once()
                content = stream.call_args.args[0].item.content[0]
                ids = [a.source.id for a in content.annotations]
                self.assertEqual(ids, valid if route == valid else [])
