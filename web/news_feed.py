"""Curated authoritative-news read model with source allow-listing and deduplication."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from config import settings

DEFAULT_PATH = settings.DATA_DIR / "news_feed.v1.json"
SOURCE_REGISTRY = {
    "证券时报": "authoritative_financial_media",
    "上海证券报": "authoritative_financial_media",
    "中国证券报": "authoritative_financial_media",
    "新华社": "central_media",
    "巨潮资讯": "company_disclosure",
}


class NewsFeedError(ValueError):
    pass


@dataclass(frozen=True)
class NewsItem:
    title: str
    source: str
    published_at: str
    url: str
    summary: str
    classification: str
    topics: tuple[str, ...]


@dataclass(frozen=True)
class NewsFeed:
    schema_version: int
    items: tuple[NewsItem, ...]


def load_news_feed(path: Path = DEFAULT_PATH) -> NewsFeed:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise NewsFeedError("不支持的新闻数据契约。")
    seen = set()
    items = []
    for raw in payload.get("items", []):
        if raw["source"] not in SOURCE_REGISTRY:
            raise NewsFeedError(f"新闻源未在白名单：{raw['source']}")
        if raw["url"] in seen:
            continue
        seen.add(raw["url"])
        items.append(NewsItem(**{**raw, "topics": tuple(raw.get("topics", []))}))
    items.sort(key=lambda item: item.published_at, reverse=True)
    return NewsFeed(schema_version=1, items=tuple(items))
