# OpenAI ChatKit advanced samples

Each sample pairs a React and Vite frontend with a FastAPI server. The server uses the [ChatKit Python SDK](https://openai.github.io/chatkit-python/) and the [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/). Pick a sample to see how a conversation can change the app around it.

## Quickstart

1. Use a Bash shell on macOS, Linux or WSL. Install Node.js 24 LTS or Node.js 22 (22.13+), npm 9+, Python 3.11+, and [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.14 or later.
2. Set `OPENAI_API_KEY` in the shell that starts the backend. Keep it out of browser code and `VITE_` variables. The launcher unsets the key for the frontend and the backend dependency installer. Chat, image generation, and transcription use the OpenAI API and may incur charges.
3. Run one command from the repository root. Open the local URL once both servers are ready.

| Sample | Try this first | Command | App | API port |
| --- | --- | --- | --- | --- |
| [Cat Lounge](examples/cat-lounge) | Name a cat, then type `/care` | `npm run cat-lounge` | [localhost:5170](http://localhost:5170) | 8000 |
| [Customer Support](examples/customer-support) | Change a seat and check the itinerary | `npm run customer-support` | [localhost:5171](http://localhost:5171) | 8001 |
| [News Guide](examples/news-guide) | Open a story and ask for a summary | `npm run news-guide` | [localhost:5172](http://localhost:5172) | 8002 |
| [Metro Map](examples/metro-map) | Plan a route and click a station source | `npm run metro-map` | [localhost:5173](http://localhost:5173) | 8003 |

From a sample directory, `npm ci --ignore-scripts && npm start` runs the same launcher. It installs the frontend and backend from their lockfiles. The apps include a local ChatKit domain key and use Vite to proxy requests to the backend. Stop both servers with Ctrl+C. Restarting the backend resets the in-memory data.

Keep the [shared Python helpers](shared/chatkit_sample) alongside the examples when copying a sample. The backend installs them automatically. Each demo uses a separate browser cookie and in-memory store. Tabs on the same host share that demo’s session. Sessions expire after an hour of inactivity. Use a separate browser profile to start independently.

These demos use fictional data and unauthenticated endpoints on loopback. Read [Running the samples safely](SECURITY.md#running-the-samples-safely) before exposing a sample to other users.

## Feature index

Follow the [integration guide](agents.md) to trace a request from the browser to an agent and back. Each sample also has a walkthrough.

| What you want to build | Start here |
| --- | --- |
| A read-only widget | Cat Lounge’s [profile card](examples/cat-lounge/backend/app/widgets/profile_card_widget.py) |
| A picker with client and server actions | The [name picker](examples/cat-lounge/backend/app/widgets/name_suggestions_widget.py) and [action handler](examples/cat-lounge/backend/app/server.py) |
| A command that sends a message | [Cat Lounge’s `/care` menu](examples/cat-lounge/frontend/src/components/ChatKitPanel.tsx) |
| A confirmation before changing data | The [cancellation card](examples/customer-support/backend/app/flight_cancellation.py) and [saved choices](examples/customer-support/backend/app/server.py) |
| A panel that updates during a conversation | [Support tools](examples/customer-support/backend/app/support_agent.py) and the [profile loader](examples/customer-support/frontend/src/hooks/useCustomerContext.ts) |
| Photos and dictation | The [attachment store](examples/customer-support/backend/app/attachment_store.py) and [transcription handler](examples/customer-support/backend/app/server.py) |
| Answers about the open page | The [article header and composer](examples/news-guide/frontend/src/components/ChatKitPanel.tsx) and [news tools](examples/news-guide/backend/app/agents/news_agent.py) |
| Mentions, previews and agent selection | [Tag search](examples/news-guide/frontend/src/hooks/useTags.ts), [preview widgets](examples/news-guide/backend/app/widgets/preview_widgets.py) and [agent routing](examples/news-guide/backend/app/server.py) |
| Clickable route annotations and a client tool | [Metro tools](examples/metro-map/backend/app/agents/metro_map_agent.py) and [canvas callbacks](examples/metro-map/frontend/src/components/ChatKitPanel.tsx) |

## Choosing models

Use [GPT-6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol/) for everyday tool use, [GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra/) for complex routes and [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna/) for short, focused tasks. The [model selection guide](https://developers.openai.com/api/docs/guides/model-selection/) explains the tradeoffs.

| Feature | Default | Where to change it |
| --- | --- | --- |
| Cat care and widgets | `gpt-6-luna` | [Cat agent](examples/cat-lounge/backend/app/cat_agent.py) |
| Cat images | [`gpt-image-2.6-flare`](https://developers.openai.com/api/docs/models/gpt-image-2.6-flare/) for interactive generation | [Image tool](examples/cat-lounge/backend/app/cat_agent.py) |
| Airline support, attachments and bookings | `gpt-6.2-sol` | [Support agent](examples/customer-support/backend/app/support_agent.py) |
| Dictation | [`gpt-transcribe`](https://developers.openai.com/api/docs/guides/speech-to-text/) for recorded clips | [Transcription handler](examples/customer-support/backend/app/server.py) |
| Metro routes and map edits | `gpt-6.3-astra` | [Metro agent](examples/metro-map/backend/app/agents/metro_map_agent.py) |
| Articles and local events | `gpt-6.2-sol` | [News agent](examples/news-guide/backend/app/agents/news_agent.py), [event finder](examples/news-guide/backend/app/agents/event_finder_agent.py) |
| Puzzles | `gpt-6-luna` | [Puzzle agent](examples/news-guide/backend/app/agents/puzzle_agent.py) |
| Conversation titles | `gpt-6-luna` with low reasoning effort | [Support](examples/customer-support/backend/app/title_agent.py), [Metro](examples/metro-map/backend/app/agents/title_agent.py), [News](examples/news-guide/backend/app/agents/title_agent.py) |

The samples use medium reasoning effort and low verbosity for Sol and Astra. For a [lower-cost demo](https://developers.openai.com/api/docs/models/), set an agent’s `model=` argument or `MODEL` constant to `"gpt-6-luna"` and restart that backend.

Cat Lounge sets its title from the cat’s name. Its image model is configured separately on the image tool. Keep the partial image count in sync with the [stream converter](examples/cat-lounge/backend/app/server.py).

## Local checks

Run the following commands from a sample’s `backend` directory. The tests use local requests and placeholder credentials.

```sh
uv sync --locked
uv audit --locked
uv run --locked ruff check app tests ../../../tests ../../../shared/chatkit_sample
uv run --locked ruff format --check app tests ../../../tests ../../../shared/chatkit_sample
uv run --locked ty check app ../../../shared/chatkit_sample
uv run --locked python -m unittest discover -s ../../../tests -v
uv run --locked python -m unittest discover -s tests -v
```

Run the frontend checks from the same sample’s `frontend` directory. The lint command runs [Biome](biome.json) with React and type-aware rules. The type check uses TypeScript 7.

```sh
npm ci --ignore-scripts
npm run lint
npm run typecheck
npm run test --if-present
npm run build
```

Install the browser test dependency with `npm ci --ignore-scripts` at the repository root. After installing the backend and building the frontend, run both checks from `frontend`. They use Chrome by default. Set `CHROME_PATH` to use a different Chromium executable.

```sh
node --experimental-strip-types ../../../tests/layout.ts
node --experimental-strip-types ../../../tests/browser.ts
```

The [layout check](tests/layout.ts) uses local fixtures. The [browser integration check](tests/browser.ts) runs two browser contexts against Vite and the sample’s real FastAPI server. Both use a stand-in for the hosted ChatKit element. The integration check substitutes a local reply for model inference and needs no API key.

[GitHub Actions](.github/workflows/ci.yml) runs these checks on pull requests and pushes to `main`. It tests Python 3.11 and 3.15, uses Node.js 24, and audits the locked Python and npm dependencies.

## HO HO HO! MERRY CHRISTMASS!
<!-- advisory-M1 -->
