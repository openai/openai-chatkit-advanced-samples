"""Offline identity and reload checks for the News Guide data stores."""

import json
import tempfile
import unittest
from pathlib import Path

from app.data.article_store import ArticleStore
from app.data.event_store import EventStore


def write_records(root: Path, kind: str, identities: list[str]) -> None:
    rows = []
    if kind == "article":
        (root / "articles").mkdir(exist_ok=True)
    for index, identity in enumerate(identities):
        if kind == "article":
            filename = f"synthetic-{index}.md"
            (root / "articles" / filename).write_text(
                f"Synthetic content {index}", encoding="utf-8"
            )
            rows.append(
                {
                    "id": identity,
                    "title": f"Synthetic article {index}",
                    "heroImage": "fixture.png",
                    "heroImageUrl": "/fixture.png",
                    "url": f"/articles/{identity}",
                    "filename": filename,
                    "date": "2026-01-01T12:00:00Z",
                    "author": "Example Author",
                    "tags": [],
                    "keywords": [],
                }
            )
        else:
            rows.append(
                {
                    "id": identity,
                    "title": f"Synthetic event {index}",
                    "date": "2026-01-01",
                    "dayOfWeek": "Thursday",
                    "time": "12:00",
                    "location": "Example Hall",
                    "details": f"Synthetic details {index}",
                    "category": "Fixture",
                    "keywords": [],
                }
            )
    filename = "articles.json" if kind == "article" else "events.json"
    (root / filename).write_text(json.dumps(rows), encoding="utf-8")


def create_store(root: Path, kind: str):
    return ArticleStore(root) if kind == "article" else EventStore(root)


def records(store, kind: str):
    values = store.list_metadata() if kind == "article" else store.list_events()
    return [value.model_dump() for value in values]


class MetadataTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_duplicate_ids_are_rejected_instead_of_overwriting_records(self):
        for kind in ("article", "event"):
            for ids in (["same", "same"], ["same", "other", "same"]):
                with self.subTest(kind=kind, ids=ids):
                    write_records(self.root, kind, ids)
                    with self.assertRaisesRegex(ValueError, "same"):
                        create_store(self.root, kind)

    def test_failed_reload_preserves_the_snapshot_and_allows_recovery(self):
        for kind in ("article", "event"):
            with self.subTest(kind=kind):
                write_records(self.root, kind, ["old-a", "old-b"])
                store = create_store(self.root, kind)
                before = records(store, kind)
                write_records(self.root, kind, ["new", "duplicate", "duplicate"])
                with self.assertRaisesRegex(ValueError, "duplicate"):
                    store.reload()
                self.assertEqual(records(store, kind), before)
                lookup = store.get_article if kind == "article" else store.get_event
                self.assertIsNotNone(lookup("old-a"))
                self.assertIsNone(lookup("new"))

                write_records(self.root, kind, ["old-b", "new"])
                store.reload()
                self.assertEqual([row["id"] for row in records(store, kind)], ["old-b", "new"])
                self.assertIsNone(lookup("old-a"))
                self.assertIsNotNone(lookup("new"))

    def test_unique_ids_preserve_source_order_and_distinct_payloads(self):
        for kind in ("article", "event"):
            with self.subTest(kind=kind):
                write_records(self.root, kind, ["second", "first"])
                store = create_store(self.root, kind)
                result = records(store, kind)
                self.assertEqual([row["id"] for row in result], ["second", "first"])
                self.assertNotEqual(result[0]["title"], result[1]["title"])
                self.assertEqual(records(store, kind), result)

    def test_case_distinct_ids_remain_distinct(self):
        for kind in ("article", "event"):
            with self.subTest(kind=kind):
                write_records(self.root, kind, ["Example", "example"])
                self.assertEqual(len(records(create_store(self.root, kind), kind)), 2)

    def test_successful_reload_can_replace_records_and_then_clear_them(self):
        for kind in ("article", "event"):
            with self.subTest(kind=kind):
                write_records(self.root, kind, ["original"])
                store = create_store(self.root, kind)
                write_records(self.root, kind, ["replacement"])
                store.reload()
                self.assertEqual([row["id"] for row in records(store, kind)], ["replacement"])
                write_records(self.root, kind, [])
                store.reload()
                self.assertEqual(records(store, kind), [])
