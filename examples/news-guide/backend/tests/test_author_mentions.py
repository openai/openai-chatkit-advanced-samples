"""Exercise a picker selection through the converter and registered tool without inference."""

import json
import unittest
from datetime import UTC, datetime

from agents.tool_context import ToolContext
from chatkit.types import ThreadMetadata, UserMessageTagContent

from app.agents.news_agent import get_articles_by_author_id
from app.main import list_article_tags
from app.request_context import RequestContext
from app.server import NewsAssistantServer


class AuthorMentionTest(unittest.IsolatedAsyncioTestCase):
    async def test_tag_resolves_only_the_selected_author(self):
        for name, other in [("王明", "王明华"), ("O’Connor", "O’Connor Jones")]:
            with self.subTest(name=name):
                await self.check_selection(name, other)

    async def check_selection(self, name, other):
        server = NewsAssistantServer()
        first, second, *_ = server.article_store.list_metadata()
        first.author, second.author = name, other
        tags = (await list_article_tags(server))["tags"]
        entity = next(t["entity"] for t in tags if t["entity"]["title"] == name)
        author_id = entity["data"]["author_id"]
        self.assertTrue(author_id)
        self.assertEqual(entity["id"], f"author:{author_id}")

        tag = UserMessageTagContent(
            id=entity["id"], text=entity["title"], data={"author_id": "untrusted"}
        )
        content = await server.thread_item_converter.tag_to_message_content(tag)
        self.assertIn(f"<AUTHOR_REFERENCE>{author_id}</AUTHOR_REFERENCE>", content["text"])

        thread = ThreadMetadata(id="news", created_at=datetime.now(UTC))
        agent, context = server._select_agent(thread, None, RequestContext())
        tool = get_articles_by_author_id
        self.assertIn(tool, agent.tools)
        args = json.dumps({"author_id": author_id})
        call = ToolContext(
            context=context, tool_name=tool.name, tool_call_id="mention", tool_arguments=args
        )
        result = await tool.on_invoke_tool(call, args)
        [article] = result.articles
        self.assertEqual(article.id, first.id)
        self.assertNotIn("content", article.model_dump())
