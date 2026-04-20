"""TradingView scanner — aggregate technical ratings (Recommend.All). Cache 1h."""
from typing import Optional, Tuple
import requests
from loguru import logger

from .cache import cache

_SCAN_URL = "https://scanner.tradingview.com/america/scan"
_CRYPTO_URL = "https://scanner.tradingview.com/crypto/scan"
_HEADERS   = {
    "User-Agent": "Mozilla/5.0 (compatible; InvestAI/1.0)",
    "Content-Type": "application/json",
    "Origin": "https://www.tradingview.com",
    "Referer": "https://www.tradingview.com/",
}
_TTL = 3600  # 1 hour

_COLUMNS = ["Recommend.All", "Recommend.MA", "Recommend.Other"]

# Best-effort exchange mapping for common symbols
_EXCHANGE_MAP = {
    "AAPL": "NASDAQ", "MSFT": "NASDAQ", "GOOGL": "NASDAQ", "GOOG": "NASDAQ",
    "AMZN": "NASDAQ", "NVDA": "NASDAQ", "META": "NASDAQ", "TSLA": "NASDAQ",
    "NFLX": "NASDAQ", "INTC": "NASDAQ", "AMD": "NASDAQ", "QCOM": "NASDAQ",
    "JPM": "NYSE", "BAC": "NYSE", "GS": "NYSE", "MS": "NYSE", "WMT": "NYSE",
    "XOM": "NYSE", "CVX": "NYSE", "JNJ": "NYSE", "V": "NYSE", "MA": "NYSE",
}


def _tv_ticker(symbol: str) -> Tuple[str, str]:
    """Return (tv_ticker, scan_url)."""
    sym = symbol.upper()
    if sym.endswith("-USD"):
        base = sym.replace("-USD", "")
        return f"BINANCE:{base}USDT", _CRYPTO_URL
    exchange = _EXCHANGE_MAP.get(sym, "NASDAQ")
    return f"{exchange}:{sym}", _SCAN_URL


def _query(tv_ticker: str, url: str) -> Optional[float]:
    payload = {
        "symbols": {"tickers": [tv_ticker], "query": {"types": []}},
        "columns": _COLUMNS,
    }
    try:
        r = requests.post(url, json=payload, headers=_HEADERS, timeout=6)
        r.raise_for_status()
        rows = r.json().get("data", [])
        if rows and rows[0].get("d"):
            val = rows[0]["d"][0]  # Recommend.All
            if val is not None:
                return float(val)
    except Exception:
        pass
    return None


def get_signal(symbol: str) -> dict:
    """
    Returns {"direction": "bullish"|"bearish"|"neutral", "confidence": 0-1, "reason": str, "ok": bool}
    Recommend.All range: -1 (strong sell) → 0 (neutral) → +1 (strong buy).
    Thresholds: > 0.1 bullish, < -0.1 bearish.
    """
    key = f"tv_{symbol}"
    cached = cache.get(key)
    if cached is not None:
        return cached

    tv_tick, url = _tv_ticker(symbol)
    score = _query(tv_tick, url)

    # Fallback: if crypto failed on Binance, try Coinbase
    if score is None and symbol.upper().endswith("-USD"):
        base = symbol.upper().replace("-USD", "")
        score = _query(f"COINBASE:{base}USD", _CRYPTO_URL)

    # Fallback: if NASDAQ failed, try NYSE
    if score is None and not symbol.upper().endswith("-USD"):
        score = _query(f"NYSE:{symbol.upper()}", _SCAN_URL)

    if score is None:
        result = {"direction": "neutral", "confidence": 0.0,
                  "reason": "TradingView data unavailable", "ok": False}
        cache.set(key, result, ttl=300)
        return result

    if score > 0.5:
        direction, label = "bullish", "Strong Buy"
    elif score > 0.1:
        direction, label = "bullish", "Buy"
    elif score < -0.5:
        direction, label = "bearish", "Strong Sell"
    elif score < -0.1:
        direction, label = "bearish", "Sell"
    else:
        direction, label = "neutral", "Neutral"

    conf   = min(abs(score) * 0.9, 0.85)
    result = {"direction": direction, "confidence": conf,
              "reason": f"TradingView: {label} ({score:+.3f})", "ok": True}

    cache.set(key, result, ttl=_TTL)
    return result


def health_check() -> dict:
    try:
        score = _query("NASDAQ:AAPL", _SCAN_URL)
        return {"status": "ok" if score is not None else "error", "latency_ms": -1}
    except Exception as exc:
        return {"status": "error", "latency_ms": -1, "error": str(exc)}
