"""CBOE VIX — fear gauge. No API key required. Cache 1h."""
from typing import Optional
import time
import yfinance as yf
from loguru import logger

from .cache import cache

_TTL      = 3600  # 1 hour
_HIGH_VIX = 30.0  # penalise confidence
_EXTREME  = 40.0  # block trades regardless of direction


def get_vix() -> Optional[float]:
    key = "vix_level"
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        ticker = yf.Ticker("^VIX")
        hist   = ticker.history(period="2d", interval="1d")
        if not hist.empty:
            val = float(hist["Close"].iloc[-1])
            cache.set(key, val, ttl=_TTL)
            return val
    except Exception as exc:
        logger.warning(f"VIX fetch failed: {exc}")
    return None


def get_signal() -> dict:
    """
    Returns {
        "vix": float | None,
        "level": "low" | "elevated" | "high" | "extreme",
        "confidence_penalty": 0.0-0.3,
        "block": bool,
        "reason": str,
        "ok": bool
    }
    """
    key = "vix_signal"
    cached = cache.get(key)
    if cached is not None:
        return cached

    vix = get_vix()

    if vix is None:
        result = {"vix": None, "level": "unknown", "confidence_penalty": 0.0,
                  "block": False, "reason": "VIX unavailable", "ok": False}
        cache.set(key, result, ttl=300)
        return result

    if vix >= _EXTREME:
        result = {"vix": vix, "level": "extreme", "confidence_penalty": 0.30,
                  "block": True, "reason": f"VIX {vix:.1f} — extreme fear (≥{_EXTREME}), blocking trades", "ok": True}
    elif vix >= _HIGH_VIX:
        penalty = min((vix - _HIGH_VIX) / (_EXTREME - _HIGH_VIX) * 0.20, 0.20)
        result  = {"vix": vix, "level": "high", "confidence_penalty": round(penalty, 2),
                   "block": False, "reason": f"VIX {vix:.1f} — high fear, confidence -{penalty*100:.0f}%", "ok": True}
    elif vix >= 20:
        result = {"vix": vix, "level": "elevated", "confidence_penalty": 0.0,
                  "block": False, "reason": f"VIX {vix:.1f} — elevated volatility", "ok": True}
    else:
        result = {"vix": vix, "level": "low", "confidence_penalty": 0.0,
                  "block": False, "reason": f"VIX {vix:.1f} — calm market", "ok": True}

    cache.set(key, result, ttl=_TTL)
    return result


def health_check() -> dict:
    try:
        t0  = time.time()
        vix = get_vix()
        ms  = int((time.time() - t0) * 1000)
        return {"status": "ok" if vix is not None else "error",
                "latency_ms": ms, "vix": vix}
    except Exception as exc:
        return {"status": "error", "latency_ms": -1, "error": str(exc)}
