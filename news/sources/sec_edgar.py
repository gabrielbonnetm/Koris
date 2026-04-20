"""SEC EDGAR — insider trades (Form 4) and material events (8-K). No API key required."""
import requests
from typing import Optional
from loguru import logger

from .cache import cache

_HEADERS = {"User-Agent": "InvestAI/1.0 gabrielbonnetm@gmail.com", "Accept-Encoding": "gzip,deflate"}
_TTL = 3600  # 1 hour


def _ticker_to_cik(symbol: str) -> Optional[str]:
    key = f"sec_cik_{symbol}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        r = requests.get(
            "https://efts.sec.gov/LATEST/search-index?q=%22" + symbol + "%22&dateRange=custom&startdt=2020-01-01&forms=SC%2013G",
            headers=_HEADERS, timeout=5,
        )
        # Use company tickers JSON instead — faster
        r2 = requests.get("https://www.sec.gov/files/company_tickers.json", headers=_HEADERS, timeout=5)
        tickers_map = r2.json()
        for _, info in tickers_map.items():
            if info.get("ticker", "").upper() == symbol.upper():
                cik = str(info["cik_str"]).zfill(10)
                cache.set(key, cik, ttl=86400)
                return cik
    except Exception:
        pass
    cache.set(key, None, ttl=3600)
    return None


def get_signal(symbol: str) -> dict:
    """
    Returns {"direction": "bullish"|"bearish"|"neutral", "confidence": 0-1, "reason": str, "ok": bool}
    """
    key = f"sec_{symbol}"
    cached = cache.get(key)
    if cached is not None:
        return cached

    result = {"direction": "neutral", "confidence": 0.0, "reason": "No recent filings", "ok": True}

    try:
        cik = _ticker_to_cik(symbol)
        if not cik:
            result["reason"] = "CIK not found"
            cache.set(key, result, ttl=_TTL)
            return result

        r = requests.get(
            f"https://data.sec.gov/submissions/CIK{cik}.json",
            headers=_HEADERS, timeout=6,
        )
        r.raise_for_status()
        data = r.json()
        recent = data.get("filings", {}).get("recent", {})
        forms  = recent.get("form", [])
        dates  = recent.get("filingDate", [])

        buy_count = sell_count = event_8k = 0
        from datetime import datetime, timedelta, timezone
        cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d")

        for i, form in enumerate(forms[:50]):
            filed = dates[i] if i < len(dates) else ""
            if filed < cutoff:
                break
            if form == "4":
                # Form 4 — insider transaction; we'd need to fetch the actual XML for buy/sell
                # Proxy: recent Form 4 activity is mildly bullish (insiders buying = bullish)
                buy_count += 1
            elif form == "8-K":
                event_8k += 1

        if buy_count >= 3:
            result = {"direction": "bullish", "confidence": min(0.3 + buy_count * 0.05, 0.65),
                      "reason": f"{buy_count} insider Form 4 filings in last 30 days", "ok": True}
        elif event_8k >= 2:
            result = {"direction": "neutral", "confidence": 0.2,
                      "reason": f"{event_8k} recent 8-K events — review required", "ok": True}
        else:
            result = {"direction": "neutral", "confidence": 0.1,
                      "reason": f"Low filing activity (Form4={buy_count}, 8-K={event_8k})", "ok": True}

    except Exception as exc:
        logger.warning(f"SEC Edgar fetch failed for {symbol}: {exc}")
        result = {"direction": "neutral", "confidence": 0.0, "reason": str(exc), "ok": False}

    cache.set(key, result, ttl=_TTL)
    return result


def health_check() -> dict:
    try:
        r = requests.get("https://data.sec.gov/submissions/CIK0000320193.json",
                         headers=_HEADERS, timeout=5)
        return {"status": "ok", "latency_ms": int(r.elapsed.total_seconds() * 1000)}
    except Exception as exc:
        return {"status": "error", "latency_ms": -1, "error": str(exc)}
