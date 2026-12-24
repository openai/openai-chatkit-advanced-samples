# Metro Map

Plan a route or extend the fictional Orbital Transit network. Conversations in one browser session share a map until the session expires or you restart the backend.

## Quickstart

Follow the [setup instructions](../../README.md#quickstart), run `npm run metro-map` from the repository root and open [localhost:5173](http://localhost:5173).

## Try it

- Ask “Plan a route from Cinderia to Lyra Verge.” Click a station source in the reply to focus it on the map.
- Type `@`, choose **Cinderia** from the suggestions and ask about that station.
- In **Select** mode, drag across a group of stations and ask “Tell me about the selected stations.” Switch to **Pan** to move around the canvas.
- Ask “Add a new station named Aurora.” Choose a line on the card and use an arrow to pick an end. You can also use **Add station** on the map to append a stop directly.

## Follow the code

- The [agent](backend/app/agents/metro_map_agent.py) reads the network with `get_map`, `list_lines`, `list_stations` and `get_station`. The `plan_route` tool checks each pair of stops against the map before attaching station sources.
- The [React panel](frontend/src/components/ChatKitPanel.tsx) returns the selected station IDs to the `get_selected_stations` client tool. It also handles the chat header’s theme toggle and locks map interactions while a response streams.
- The [server](backend/app/server.py) handles `line.select`, records `<LINE_SELECTED>` and sends a `location_select_mode` effect. Switching conversations clears the arrows. The [canvas](frontend/src/components/MetroMapCanvas.tsx) sends the chosen end back to chat.
- The [station form](frontend/src/components/MapPanel.tsx) sends a name and line ID to `POST /map/stations`. The form and the agent use the same [placement code](backend/app/data/metro_map_store.py). Reload another tab in that session to see the latest additions.
