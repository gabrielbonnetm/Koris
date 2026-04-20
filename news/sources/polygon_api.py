"""Polygon.io — news + market data. Free key: 5 req/min. Cache 5min."""
import requests
from loguru import logger

from .cache import cache

_BASE = "https://api.polygon.io"
_TTL  = 300  # 5 min


def get_signal(symbol: str, api_key: str) -> dict:
    """
    Returns {"direction": "bullish"|"bearish"|"neutral", "confidence": 0-1, "reason": str, "ok": bool}
    Fetches recent news from Polygon and scores sentiment via publisher/insight fields.
    """
    if not api_key:
        return {"direction": "neutral", "confidence": 0.0, "reason": "No Polygon API key", "ok": False}

    key = f"poly_{symbol}"
    cached = cache.get(key)
    if cached is not None:
        return cached

    try:
        r = requests.get(
            f"{_BASE}/v2/reference/news",
            params={"ticker": symbol, "apiKey": api_key, "limit": 10, "order": "desc"},
            timeout=6,
        )

        if r.status_code == 429:
            result = {"direction": "neutral", "confidence": 0.0,
                      "reason": "Polygon rate limit — retry in 60s", "ok": False}
            cache.set(key, result, ttl=60)
            return result

        r.raise_for_status()
        data = r.json()

        articles = data.get("results", [])
        if not articles:
            result = {"direction": "neutral", "confidence": 0.0, "reason": "No Polygon news", "ok": True}
            cache.set(key, result, ttl=_TTL)
            return result

        # Polygon v2 news includes insights[].sentiment for some articles
        bull = bear = neutral = 0
        for art in articles:
            for ins in art.get("insights", []):
                if ins.get("ticker", "").upper() == symbol.upper():
                    sent = ins.get("sentiment", "").lower()
                    if sent == "positive":
                        bull += 1
                    elif sent == "negative":
                        bear += 1
                    else:
                        neutral += 1

        total = bull + bear + neutral
        if total == 0:
            result = {"direction": "neutral", "confidence": 0.1,
                      "reason": f"Polygon: {len(articles)} articles, no sentiment data", "ok": True}
        else:
            bull_pct = bull / total
            bear_pct = bear / total
            if bull_pct > 0.5:
                result = {"direction": "bullish", "confidence": min(bull_pct * 0.8, 0.8),
                          "reason": f"Polygon: {bull}/{total} bullish insights", "ok": True}
            elif bear_pct > 0.5:
                result = {"direction": "bearish", "confidence": min(bear_pct * 0.8, 0.8),
                          "reason": f"Polygon: {bear}/{total} bearish insights", "ok": True}
            else:
                result = {"direction": "neutral", "confidence": 0.2,
                          "reason": f"Polygon: mixed ({bull}↑ {bear}↓ {neutral}~)", "ok": True}

    except Exception as exc:
        logger.warning(f"Polygon fetch failed for {symbol}: {exc}")
        result = {"direction": "neutral", "confidence": 0.0, "reason": str(exc), "ok": False}

    cache.set(key, result, ttl=_TTL)
    return result


def health_check(api_key: str) -> dict:
    if not api_key:
        return {"status": "unconfigured", "latency_ms": -1}
    try:
        r = requests.get(f"{_BASE}/v2/reference/news", params={"ticker": "AAPL", "apiKey": api_key, "limit": 1}, timeout=5)
        return {"status": "ok" if r.ok else "error", "latency_ms": int(r.elapsed.total_seconds() * 1000)}
    except Exception as exc:
        return {"status": "error", "latency_ms": -1, "error": str(exc)}
