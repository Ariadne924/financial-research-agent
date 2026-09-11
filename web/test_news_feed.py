import json
import tempfile
import unittest
from pathlib import Path

from web.news_feed import NewsFeedError, load_news_feed


class NewsFeedTest(unittest.TestCase):
    def test_feed_deduplicates_urls_and_preserves_source_labels(self):
        payload = {
            "schema_version": 1,
            "items": [
                {
                    "title": "A",
                    "source": "证券时报",
                    "published_at": "2026-01-02T10:00:00+08:00",
                    "url": "https://www.stcn.com/a",
                    "summary": "短摘要",
                    "classification": "authoritative_media_fact",
                    "topics": ["锗"],
                },
                {
                    "title": "A duplicate",
                    "source": "证券时报",
                    "published_at": "2026-01-02T10:01:00+08:00",
                    "url": "https://www.stcn.com/a",
                    "summary": "短摘要",
                    "classification": "authoritative_media_fact",
                    "topics": ["锗"],
                },
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "news.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            feed = load_news_feed(path)
        self.assertEqual(len(feed.items), 1)
        self.assertEqual(feed.items[0].source, "证券时报")

    def test_unknown_source_is_rejected(self):
        payload = {
            "schema_version": 1,
            "items": [
                {
                    "title": "A",
                    "source": "自媒体",
                    "published_at": "2026-01-01",
                    "url": "https://example.com/a",
                    "summary": "x",
                    "classification": "opinion",
                    "topics": [],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "news.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(NewsFeedError):
                load_news_feed(path)


if __name__ == "__main__":
    unittest.main()
