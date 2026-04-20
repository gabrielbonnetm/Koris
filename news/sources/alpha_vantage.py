"""Alpha Vantage — news sentiment endpoint. Free key: 25 req/day. Cache 30min."""
import requests
from loguru import logger

from .cache import cache

_BASE = "https://www.alphavantage.co/query"
_TTL  = 1800  # 30 min


def get_signal(symbol: str, api_key: str) -> dict:
    """
    Returns {"direction": "bullish"|"bearish"|"neutral", "confidence": 0-1, "reason": str, "ok": bool}
    Uses the NEWS_SENTIMENT endpoint — batches all symbols sharing one daily quota.
    """
    if not api_key:
        return {"direction": "neutral", "confidence": 0.0, "reason": "No Alpha Vantage API key", "ok": False}

    key = f"av_{symbol}"
    cached = cache.get(key)
    if cached is not None:
        return cached

    try:
        r = requests.get(_BASE, params={
            "function":  "NEWS_SENTIMENT",
            "tickers":   symbol,
            "apikey":    api_key,
            "limit":     20,
            "sort":      "LATEST",
        }, timeout=8)
        r.raise_for_status()
        data = r.json()

        if "Note" in data or "Information" in data:
            result = {"direction": "neutral", "confidence": 0.0,
                      "reason": "Alpha Vantage rate limit reached", "ok": False}
            cache.set(key, result, ttl=300)
            return result

        feed = data.get("feed", [])
        if not feed:
            result = {"direction": "neutral", "confidence": 0.0, "reason": "No AV news", "ok": True}
            cache.set(key, result, ttl=_TTL)
            return result

        score_sum = count = 0
        for item in feed[:10]:
            for ts in item.get("ticker_sentiment", []):
                if ts.get("ticker", "").upper() == symbol.upper():
                    try:
                        score_sum += float(ts.get("ticker_sentiment_score", 0))
                        count += 1
                    except (TypeError, ValueError):
                        pass

        if count == 0:
            result = {"direction": "neutral", "confidence": 0.0, "reason": "No ticker match in AV feed", "ok": True}
        else:
            avg = score_sum / count
            # AV score: > 0.15 bullish, < -0.15 bearish
            if avg > 0.15:
                result = {"direction": "bullish", "confidence": min(avg * 1.5, 0.9),
                          "reason": f"AV sentiment score {avg:.3f} ({count} articles)", "ok": True}
            elif avg < -0.15:
                result = {"direction": "bearish", "confidence": min(abs(avg) * 1.5, 0.9),
                          "reason": f"AV sentiment score {avg:.3f} ({count} articles)", "ok": True}
            else:
                result = {"direction": "neutral", "confidence": abs(avg),
                          "reason": f"AV sentiment neutral ({avg:.3f})", "ok": True}

    except Exception as exc:
        logger.warning(f"Alpha Vantage fetch failed for {symbol}: {exc}")
        result = {"direction": "neutral", "confidence": 0.0, "reason": str(exc), "ok": False}

    cache.set(key, result, ttl=_TTL)
    return result


def health_check(api_key: str) -> dict:
    if not api_key:
        return {"status": "unconfigured", "latency_ms": -1}
    try:
        r = requests.get(_BASE, params={"function": "NEWS_SENTIMENT", "tickers": "AAPL",
                                        "apikey": api_key, "limit": 1}, timeout=6)
        ok = r.ok and "Note" not in r.json() and "Information" not in r.json()
        return {"status": "ok" if ok else "rate_limited", "latency_ms": int(r.elapsed.total_seconds() * 1000)}
    except Exception as exc:
        return {"status": "error", "latency_ms": -1, "error": str(exc)}
