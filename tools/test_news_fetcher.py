import unittest

from tools.news_fetcher import parse_rss


class NewsFetcherTest(unittest.TestCase):
    def test_rss_keeps_only_authoritative_domains_and_relevant_topics(self):
        fixture = """<?xml version="1.0"?><rss><channel>
        <item><title>云南锗业磷化铟扩产</title><link>https://news.google.com/articles/1</link>
        <source url="https://www.stcn.com">证券时报</source>
        <pubDate>Thu, 23 Apr 2026 08:00:00 GMT</pubDate><description>只保存必要短摘要</description></item>
        <item><title>云南锗业传闻</title><link>https://example.com/2</link>
        <pubDate>Thu, 23 Apr 2026 08:00:00 GMT</pubDate><description>自媒体</description></item>
        </channel></rss>"""
        rows = parse_rss(fixture)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "证券时报")
        self.assertIn("磷化铟", rows[0]["topics"])


if __name__ == "__main__":
    unittest.main()
