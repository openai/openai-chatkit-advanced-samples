# How the ChatKit samples work

Choose a sample in the [quickstart](README.md#quickstart). Each sample under `examples/` uses the [shared helpers](shared/chatkit_sample) for sessions, storage and streaming. Paths below are relative to that directory.

## Follow a request

1. The React app renders `frontend/src/components/ChatKitPanel.tsx`. Its `useChatKit` options set the API URL, composer, theme and event handlers. Change the starter prompts in `frontend/src/lib/config.ts`.
2. Vite forwards local API requests according to `frontend/vite.config.ts`. The FastAPI dependency in `backend/app/main.py` selects the browser’s [session](shared/chatkit_sample/sessions.py). The [request handler](shared/chatkit_sample/http.py) checks referenced objects in that session’s store before dispatching the request to ChatKit.
3. In `backend/app/server.py`, `respond` reads recent thread items, converts them to agent input and streams the result. For an example that includes the open article, see the [News Guide server](examples/news-guide/backend/app/server.py).
4. Agent tools can send messages, stream widgets or change sample data. The [Cat Lounge agent](examples/cat-lounge/backend/app/cat_agent.py) sends a client effect after feeding the cat. The [React store](examples/cat-lounge/frontend/src/store/useAppStore.ts) uses it to update the active cat’s stats.

## Choose the interaction

- **Use a server action for a decision that changes data.** The [flight confirmation](examples/customer-support/backend/app/flight_cancellation.py) identifies one departure. The [server](examples/customer-support/backend/app/server.py) checks the saved card before applying the choice and streaming a receipt.
- **Use a client action for navigation.** News Guide’s [article picker](examples/news-guide/frontend/src/components/ChatKitPanel.tsx) opens the story and forwards the action so the conversation can offer a summary.
- **Use a client tool when the agent needs a result from the browser.** Metro Map’s [client tool](examples/metro-map/frontend/src/components/ChatKitPanel.tsx) returns the selected station IDs.
- **Use an effect for a one-way update.** The [Support panel](examples/customer-support/frontend/src/hooks/useCustomerContext.ts) shows profile changes immediately and ignores updates from another conversation.

## Run the servers separately

For Cat Lounge, set `OPENAI_API_KEY` in the backend shell and run these commands from the repository root.

```sh
cd examples/cat-lounge/backend
uv sync --locked
uv run --locked uvicorn app.main:app --reload --port 8000
```

In a second terminal, start the frontend from the repository root.

```sh
cd examples/cat-lounge/frontend
npm ci --ignore-scripts
npm run dev
```

Open [localhost:5170](http://localhost:5170). For another sample, change both directories and use its API port from the [quickstart table](README.md#quickstart). If you move the backend to another port, set `BACKEND_URL` to its full origin before starting Vite.

## Domains and access

Local development uses the domain key already set in each sample. Before sharing a demo, follow the [safety guidance](SECURITY.md#running-the-samples-safely). Register the exact domain on the [ChatKit domain allowlist](https://platform.openai.com/settings/organization/security/domain-allowlist). Set the resulting public domain key in `VITE_CHATKIT_API_DOMAIN_KEY`, or `VITE_SUPPORT_CHATKIT_API_DOMAIN_KEY` for Customer Support. Keep `OPENAI_API_KEY` on the server.

The demos accept only loopback hosts. Vite preserves the browser’s Host header so the backend can check the exact Origin and generate same-origin upload URLs. Use a trusted local `BACKEND_URL`. Changing Vite’s allowed hosts alone cannot enable a public deployment.

When writing your own client, wait for the initial `threads.list` response and keep its cookie before sending concurrent requests. Two first requests without a cookie identify two separate sessions. Within one session, the backend serializes writes through the end of a streamed response. Side panels can still read during a stream.
