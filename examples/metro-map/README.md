# Metro Map

Chat-driven GUI updates for a metro map using a React Flow canvas that lets the user extend lines with new stations.

## Quickstart

1. Export `OPENAI_API_KEY` (and `VITE_CHATKIT_API_DOMAIN_KEY=domain_pk_local_dev` for local).
2. From the repo root run `npm run metro-map` (or `cd examples/metro-map && npm ci && npm run start`).
3. Go to http://localhost:5173

## Example prompts

- "Add a new station named Aurora" (line picker widget will appear)
- "Plan a route from Titan Border to Lyra Verge."
- "Tell me about @Cinderia station." (@-mention stations; need to type @ manually, copy paste won't work)
- "Tell me about the stations I've selected." (lasso some stations on the canvas first)

## Features

- The agent reads the shared map with `get_map`, `list_lines`, `list_stations` and `get_station`.
- `plan_route` checks each pair of stops against the lines on the map. Click a station source in the reply to focus it.
- The **Add station** form sends a name and line ID to `POST /map/stations`. The form and the agent both use the same [station placement code](backend/app/data/metro_map_store.py). Reload another tab to see the latest additions.
- In chat, `show_line_selector` lets you choose a line. Use the arrows to pick an end. The agent’s `add_station` tool sends the updated map to the app. Switching conversations clears the arrows.
- Progress updates: initial map fetch streams a quick progress event while loading line data.
- Entity tags: station @-mentions in the composer add `<STATION_TAG>` content for the agent and can be clicked to focus the station on the canvas. Users can trigger tag search by typing "@" in the composer or clicking the "@" button.
- Custom header action: a right-side icon toggles dark/light themes in the ChatKit header.
