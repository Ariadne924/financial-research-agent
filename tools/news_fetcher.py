"""Incrementally refresh authoritative-news metadata through a public RSS search interface."""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import html
import json
from pathlib import Path
import re
from typing import Callable
from urllib.parse import urlencode, urlparse
import xml.etree.ElementTree as ET

import requests

from config import settings

FEED_PATH = settings.DATA_DIR / "news_feed.v1.json"
SEARCH_ENDPOINT = "https://news.google.com/rss/search"
ALLOWED_DOMAINS = {
    "stcn.com": "证券时报",
    "cnstock.com": "上海证券报",
    "cs.com.cn": "中国证券报",
    "xinhuanet.com": "新华社",
    "cninfo.com.cn": "巨潮资讯",
}
KEYWORDS = ("云南锗业", "锗", "磷化铟")
USER_AGENT = "FinancialResearchAgent/0.2 (+local competition research; metadata only)"


def _text(value: str | None) -> str:
    cleaned = re.sub(r"<[^>]+>", " ", html.unescape(value or ""))
    return re.sub(r"\s+", " ", cleaned).strip()


def _source_for(url: str) -> str | None:
    hostname = (urlparse(url).hostname or "").lower()
    for domain, source in ALLOWED_DOMAINS.items():
        if hostname == domain or hostname.endswith("." + domain):
            return source
    return None


def parse_rss(xml_text: str) -> list[dict]:
    """Parse only allow-listed result metadata; article bodies are never downloaded."""
    root = ET.fromstring(xml_text)
    items = []
    for node in root.findall(".//item"):
        url = _text(node.findtext("link"))
        source_node = node.find("source")
        source_url = "" if source_node is None else source_node.attrib.get("url", "")
        source = _source_for(source_url) or _source_for(url)
        if source is None:
            continue
        published = _text(node.findtext("pubDate"))
        try:
            published_at = parsedate_to_datetime(published).astimezone(timezone.utc).isoformat()
        except (TypeError, ValueError):
            continue
        title = _text(node.findtext("title"))
        summary = _text(node.findtext("description"))[:180]
        topics = [keyword for keyword in KEYWORDS if keyword in title + summary]
        if not topics:
            continue
        items.append(
            {
                "title": title,
                "source": source,
                "published_at": published_at,
                "url": url,
                "summary": summary,
                "classification": (
                    "company_disclosure_reprint"
                    if source == "巨潮资讯"
                    else "authoritative_media_fact"
                ),
                "topics": topics,
            }
        )
    return items


def refresh_news_feed(
    path: Path = FEED_PATH,
    fetch: Callable[..., requests.Response] = requests.get,
) -> dict:
    """Fetch one RSS query, merge metadata by URL and preserve the last good cache on failure."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    query = " OR ".join(KEYWORDS)
    url = SEARCH_ENDPOINT + "?" + urlencode(
        {"q": query, "hl": "zh-CN", "gl": "CN", "ceid": "CN:zh-Hans"}
    )
    response = fetch(url, timeout=12, headers={"User-Agent": USER_AGENT})
    response.raise_for_status()
    incoming = parse_rss(response.text)
    merged = {item["url"]: item for item in payload.get("items", [])}
    for item in incoming:
        merged[item["url"]] = item
    payload["items"] = sorted(
        merged.values(), key=lambda item: item["published_at"], reverse=True
    )
    payload["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload["update_status"] = {
        "provider": "Google News RSS metadata interface",
        "accepted_new_or_updated": len(incoming),
        "source_allowlist": sorted(ALLOWED_DOMAINS),
    }
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return payload


if __name__ == "__main__":
    updated = refresh_news_feed()
    print(f"新闻元数据更新完成：{len(updated['items'])} 条。")
