# Cat Lounge frontend

Use the [Cat Lounge quickstart](../README.md#quickstart) to run both servers. If the API is already running on port 8000, run `npm ci --ignore-scripts` and `npm run dev` in this directory, then open [localhost:5170](http://localhost:5170).

- [App.tsx](src/App.tsx) connects the dashboard buttons to the chat.
- [ChatKitPanel.tsx](src/components/ChatKitPanel.tsx) handles commands and widget actions.
- [config.ts](src/lib/config.ts) sets the greeting, starter prompts, local domain key and API paths.
- [index.css](src/index.css) contains the app styles.

Vite proxies the default `/chatkit` and `/cats` paths. To point both at a different backend, set `BACKEND_URL` before starting Vite. For separate paths use `VITE_CHATKIT_API_URL` and `VITE_CAT_STATE_API_URL`. See the [integration guide](../../../agents.md#domains-and-access) before sharing a demo.
