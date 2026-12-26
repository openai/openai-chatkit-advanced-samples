# News Guide

Explore the fictional Foxhollow Dispatch. The guide can search the newsroom archive, discuss the article you have open, find local events or offer a puzzle.

## Quickstart

Follow the [setup instructions](../../README.md#quickstart), run `npm run news-guide` from the repository root and open [localhost:5172](http://localhost:5172).

## Try it

- Open a story and ask “Summarize this page.” Go back to the front page and ask again.
- Ask “Show me stories tagged parks.” Open a result from the article list.
- Type `@`, choose **Elowen Wilder** from the suggestions, then ask for that author’s stories. Selecting a suggestion attaches its ID to the request.
- Ask “What’s happening on February 22, 2025?” The guide and **Event finder** search the same [demo calendar](backend/app/data/events.json) for February 20–28, 2025. Type `/find-events` to pick a date or edit a range before sending. Select **Show details** to expand an event.
- Choose **Coffee break puzzle** in the composer and ask for a puzzle.

## Follow the code

- The [React panel](frontend/src/components/ChatKitPanel.tsx) adds an `article-id` header to ChatKit requests while a story is open. The [news agent](backend/app/agents/news_agent.py) uses `get_current_page` to load the selected article or the featured stories. Its search tools stream progress as they look up authors, tags, keywords and quotes.
- [Tag search](frontend/src/hooks/useTags.ts) shows article and author [previews](backend/app/widgets/preview_widgets.py). The [converter](backend/app/thread_item_converter.py) represents the selection as `<ARTICLE_REFERENCE>` or `<AUTHOR_REFERENCE>`. The guide looks up an author mention by exact ID with `get_articles_by_author_id`. For a typed name, `search_articles_by_author` also finds partial matches.
- The [server](backend/app/server.py) routes explicit tool choices and provides the same event store when the guide delegates to [Event finder](backend/app/agents/event_finder_agent.py). Opening an article navigates in the browser. Expanding an event replaces the saved timeline card.

To add a story, put its Markdown file in [articles](backend/app/data/articles/) and add the matching ID and filename to [articles.json](backend/app/data/articles.json). Restart the backend to reload the archive.
