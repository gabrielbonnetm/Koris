import json
import anthropic
from loguru import logger
from typing import List, Dict
from config import settings

try:
    from dashboard.log_bus import add_log
except ImportError:
    def add_log(_): pass

ANALYSIS_PROMPT = """Analyze this financial news article:
Title: {title}
Source: {source}
Content: {content}

Identify:
1. The most affected publicly traded asset (use exact ticker symbol like AAPL, TSLA, BTC-USD, or null if unclear)
2. Expected market impact direction
3. Your confidence level

Respond ONLY with this JSON, no markdown:
{{
  "asset": "TICKER or null",
  "action": "buy or sell or hold",
  "confidence": 0-100,
  "reason": "one sentence max",
  "is_fake": true or false,
  "asset_type": "stock or crypto or etf or forex or unknown"
}}"""

_FALLBACK = {
    "asset": None,
    "action": "hold",
    "confidence": 0,
    "reason": "Analysis failed",
    "is_fake": False,
    "asset_type": "unknown",
}


class NewsAnalyzer:
    def __init__(self):
        self._client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        self.last_new_count: int = 0
        self.last_skip_count: int = 0

    def analyze(self, article: Dict) -> Dict:
        prompt = ANALYSIS_PROMPT.format(
            title=article.get("title", ""),
            source=article.get("source", ""),
            content=article.get("content") or article.get("summary", ""),
        )
        title = article.get("title", "")
        add_log(f"Claude analyzing: '{title[:60]}'...")
        try:
            message = self._client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=256,
                messages=[{"role": "user", "content": prompt}],
            )
            result = json.loads(message.content[0].text)
            result["article_id"] = article.get("id", "")
            result["confidence"] = int(result.get("confidence", 0))
            score = result["confidence"] / 100.0
            action = result.get("action", "hold")
            direction = "Bullish" if action == "buy" else ("Bearish" if action == "sell" else "Neutral")
            add_log(f"Sentiment: {score:.2f} ({direction}) — {result.get('asset') or 'no ticker'}")
            return result
        except Exception as exc:
            logger.error(f"Analysis failed for '{article.get('title', '')[:60]}': {exc}")
            return {**_FALLBACK, "article_id": article.get("id", "")}

    def batch_analyze(self, articles: List[Dict], repo=None) -> List[Dict]:
        results = []
        new_count  = 0
        skip_count = 0

        for article in articles:
            title = article.get("title", "")

            if repo is not None:
                try:
                    if repo.check_duplicate(title=title):
                        skip_count += 1
                        logger.info(f"Skipping duplicate: {title[:50]}")
                        continue
                except Exception as exc:
                    logger.warning(f"Dedup check failed, proceeding: {exc}")

            result = self.analyze(article)
            results.append(result)
            new_count += 1
            logger.debug(
                f"Analyzed: {title[:55]} → "
                f"{result['action']} ({result['confidence']}%)"
            )

        self.last_new_count  = new_count
        self.last_skip_count = skip_count
        logger.info(f"News analysis: {new_count} new / {skip_count} skipped duplicates")
        return results
