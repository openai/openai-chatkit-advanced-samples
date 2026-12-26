"""Offline author-search regressions using synthetic article metadata."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.data.article_store import ArticleStore


class AuthorSearchTest(unittest.TestCase):
    def setUp(self):
        self.store = self.make_store(
            ("first", "例甲"), ("second", "示例乙"), ("third", "Example Author")
        )

    def make_store(self, *bylines):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "articles").mkdir()
        entries = []
        for identity, author in bylines:
            entries.append(
                {
                    "id": identity,
                    "title": f"Synthetic {identity}",
                    "heroImage": "fixture.png",
                    "heroImageUrl": "/fixture.png",
                    "url": f"/articles/{identity}",
                    "filename": f"{identity}.md",
                    "date": "2026-01-01T12:00:00Z",
                    "author": author,
                    "tags": [],
                    "keywords": [],
                }
            )
            (root / "articles" / f"{identity}.md").write_text(
                "Synthetic content.", encoding="utf-8"
            )
        (root / "articles.json").write_text(json.dumps(entries), encoding="utf-8")
        return ArticleStore(root)

    def ids(self, query):
        return [entry["id"] for entry in self.store.search_metadata_by_author(query)]

    def test_each_mention_selects_only_its_byline(self):
        names = [
            "例甲",
            "示例乙",
            "王明",
            "王明华",
            "Ann",
            "Anna",
            "A 甲",
            "A 乙",
            "A B",
            "A-B",
            "-",
        ]
        store = self.make_store(*[(str(i), name) for i, name in enumerate(names)])
        listed = store.list_authors()
        self.assertEqual([entry["name"] for entry in listed], sorted(names))
        authors = {entry["name"]: entry for entry in listed}
        self.assertEqual(authors["A B"]["id"], "a-b")
        for i, name in enumerate(names):
            with self.subTest(name=name):
                entry = authors[name]
                self.assertTrue(entry["id"])
                self.assertEqual(entry["articleCount"], 1)
                records = store.list_metadata_for_author_id(entry["id"])
                self.assertEqual([r.id for r in records], [str(i)])

        for query in ("王明", "Ann"):
            self.assertEqual(len(store.search_metadata_by_author(query)), 2)

    def test_mentions_group_normalized_names_in_source_order_and_skip_blanks(self):
        store = self.make_store(
            ("second", "Éva"), ("empty", ""), ("spaces", " \t\u3000"), ("first", " E\u0301VA ")
        )
        [author] = store.list_authors()
        self.assertEqual(author["name"], "Éva")
        self.assertEqual(author["articleCount"], 2)
        records = store.list_metadata_for_author_id(author["id"])
        self.assertEqual([r.id for r in records], ["second", "first"])
        self.assertEqual(records[1].author, " E\u0301VA ")

    def test_unknown_or_empty_mentions_never_fall_back_to_text_search(self):
        for author_id in ("", " ", "example", "甲", "unlisted"):
            with self.subTest(author_id=author_id):
                self.assertEqual(self.store.list_metadata_for_author_id(author_id), [])

    def test_distinct_names_without_ascii_slugs_do_not_match_each_other(self):
        for query, expected in (("例甲", ["first"]), ("示例乙", ["second"])):
            with self.subTest(query=query):
                self.assertEqual(self.ids(query), expected)

    def test_partial_unicode_names_still_match_the_actual_author_text(self):
        for query, expected in (("甲", ["first"]), ("乙", ["second"])):
            with self.subTest(query=query):
                self.assertEqual(self.ids(query), expected)

    def test_unrelated_empty_slug_queries_do_not_match_authors(self):
        for query in ("無関係", "!!!", "---"):
            with self.subTest(query=query):
                self.assertEqual(self.ids(query), [])

    def test_latin_names_and_nonempty_slug_aliases_still_work(self):
        for query in ("Example Author", "EXAMPLE AUTHOR", "example-author", "author"):
            with self.subTest(query=query):
                self.assertEqual(self.ids(query), ["third"])

    def test_empty_queries_keep_existing_empty_result(self):
        for query in ("", "   "):
            with self.subTest(query=query):
                self.assertEqual(self.ids(query), [])

    def test_shared_text_matches_keep_source_order(self):
        self.assertEqual(self.ids("例"), ["first", "second"])

    def test_author_text_is_preserved_in_results_and_stored_metadata(self):
        before = [entry.model_dump() for entry in self.store.list_metadata()]
        results = self.store.search_metadata_by_author("例甲")
        self.assertEqual(results[0]["author"], "例甲")
        self.assertEqual([entry.model_dump() for entry in self.store.list_metadata()], before)


if __name__ == "__main__":
    unittest.main()
