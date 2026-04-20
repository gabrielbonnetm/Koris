import re
import requests
import feedparser
from datetime import datetime, timezone
from loguru import logger
from typing import List, Dict, Optional
from bs4 import BeautifulSoup

from config.settings_manager import UserSettingsManager

try:
    from dashboard.log_bus import add_log
except ImportError:
    def add_log(_): pass

# All configurable RSS feeds — toggled from the Settings panel
RSS_FEEDS: Dict[str, str] = {
    "reuters":       "https://feeds.reuters.com/reuters/businessNews",
    "financial_times": "https://www.ft.com/rss/home",
    "cnbc":          "https://www.cnbc.com/id/100003114/device/rss/rss.html",
    "yahoo_finance": "https://finance.yahoo.com/news/rssindex",
    "marketwatch":   "https://feeds.marketwatch.com/marketwatch/topstories",
    "investing_com": "https://www.investing.com/rss/news.rss",
    "seeking_alpha": "https://seekingalpha.com/feed.xml",
    "nasdaq_news":   "https://www.nasdaq.com/feed/rssoutbound?category=Markets",
}

_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; InvestAI/1.0)"}


def _active_feeds() -> Dict[str, str]:
    try:
        enabled = UserSettingsManager().load().get("sources", {})
    except Exception:
        enabled = {}
    return {k: v for k, v in RSS_FEEDS.items() if enabled.get(k, True)}


def _strip_html(text: str) -> str:
    if not text:
        return ""
    return BeautifulSoup(text, "html.parser").get_text(separator=" ", strip=True)


def _fetch_full_content(url: str) -> Optional[str]:
    """Fetch article page and extract <p> text, max 500 chars. Returns None on any failure."""
    try:
        resp = requests.get(url, timeout=3, headers=_HEADERS)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        paragraphs = [
            p.get_text(strip=True)
            for p in soup.find_all("p")
            if len(p.get_text(strip=True)) > 40  # skip nav/caption noise
        ]
        content = " ".join(paragraphs)
        return content[:500] if content else None
    except Exception:
        return None


class NewsFetcher:
    def __init__(self):
        self._seen_ids: set = set()

    def fetch_rss(self, symbols: Optional[List[str]] = None) -> List[Dict]:
        articles = []
        active = _active_feeds()
        add_log(f"Fetching news from {len(active)} sources for {len(symbols or [])} symbols...")

        for source, url in active.items():
            try:
                feed = feedparser.parse(url)
                for entry in feed.entries:
                    article_id = entry.get("id") or entry.get("link", "")
                    if article_id in self._seen_ids:
                        continue
                    self._seen_ids.add(article_id)

                    title = _strip_html(entry.get("title", ""))
                    rss_summary = _strip_html(entry.get("summary", ""))
                    article_url = entry.get("link", "")

                    # Symbol filter on cheap data (title + RSS summary) before any HTTP fetch
                    if symbols:
                        combined_cheap = f"{title} {rss_summary}".upper()
                        if not any(s.upper() in combined_cheap for s in symbols):
                            continue

                    # Only fetch full content for articles that passed the symbol filter
                    full_content = _fetch_full_content(article_url)
                    if full_content:
                        content = full_content
                        content_length = "full"
                    else:
                        content = rss_summary
                        content_length = "summary"

                    articles.append({
                        "id": article_id,
                        "source": source,
                        "title": title,
                        "summary": rss_summary,
                        "content": content,
                        "content_length": content_length,
                        "url": article_url,
                        "published_at": self._parse_date(entry),
                    })
            except Exception as exc:
                logger.warning(f"Failed to fetch {source}: {exc}")

        logger.info(f"Fetched {len(articles)} articles from {list(active.keys())}")
        add_log(f"Fetched {len(articles)} relevant articles")
        return articles

    def _parse_date(self, entry) -> datetime:
        if hasattr(entry, "published_parsed") and entry.published_parsed:
            return datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
        return datetime.now(timezone.utc)
