"""
Fundamentals source — uses yfinance (free, no key) as primary.
FMP key field kept in settings for future paid-tier upgrade; ignored for now.
Metrics: P/E, ROE, debt/equity, EPS. Cache 24h.
"""
import yfinance as yf
from loguru import logger

from .cache import cache

_TTL = 86400  # 24 hours


def get_signal(symbol: str, api_key: str = "") -> dict:
    """
    Returns {"direction": "bullish"|"bearish"|"neutral", "confidence": 0-1, "reason": str, "ok": bool}
    Scores P/E, ROE, and debt/equity via yfinance .info dict.
    api_key is accepted for interface compatibility but unused (FMP API is no longer free).
    """
    if symbol.upper().endswith("-USD"):
        return {"direction": "neutral", "confidence": 0.1,
                "reason": "Crypto — no fundamentals data", "ok": True}

    key = f"fundamentals_{symbol}"
    cached = cache.get(key)
    if cached is not None:
        return cached

    try:
        info = yf.Ticker(symbol).info

        signals = []
        reasons = []

        pe = info.get("trailingPE") or info.get("forwardPE")
        if pe and pe > 0:
            if pe < 15:
                signals.append(1);  reasons.append(f"P/E {pe:.1f} (undervalued)")
            elif pe > 35:
                signals.append(-1); reasons.append(f"P/E {pe:.1f} (expensive)")
            else:
                signals.append(0);  reasons.append(f"P/E {pe:.1f}")

        roe = info.get("returnOnEquity")
        if roe is not None:
            if roe > 0.15:
                signals.append(1);  reasons.append(f"ROE {roe*100:.1f}% (strong)")
            elif roe < 0:
                signals.append(-1); reasons.append(f"ROE {roe*100:.1f}% (negative)")
            else:
                signals.append(0);  reasons.append(f"ROE {roe*100:.1f}%")

        de = info.get("debtToEquity")
        if de is not None:
            de_ratio = de / 100.0  # yfinance returns as percentage
            if de_ratio > 2.0:
                signals.append(-1); reasons.append(f"D/E {de_ratio:.2f} (high leverage)")
            elif de_ratio < 0.5:
                signals.append(1);  reasons.append(f"D/E {de_ratio:.2f} (low debt)")
            else:
                signals.append(0)

        eps = info.get("trailingEps")
        if eps is not None:
            if eps > 5:
                signals.append(1);  reasons.append(f"EPS ${eps:.2f}")
            elif eps < 0:
                signals.append(-1); reasons.append(f"EPS ${eps:.2f} (loss)")

        if not signals:
            result = {"direction": "neutral", "confidence": 0.0,
                      "reason": "No scoreable fundamentals", "ok": True}
        else:
            score = sum(signals) / len(signals)
            conf  = min(abs(score) * 0.5, 0.7)
            direction = "bullish" if score > 0.15 else "bearish" if score < -0.15 else "neutral"
            result = {"direction": direction, "confidence": conf,
                      "reason": " | ".join(reasons), "ok": True}

    except Exception as exc:
        logger.warning(f"Fundamentals signal failed for {symbol}: {exc}")
        result = {"direction": "neutral", "confidence": 0.0, "reason": str(exc), "ok": False}

    cache.set(key, result, ttl=_TTL)
    return result


def health_check(api_key: str = "") -> dict:
    import time
    try:
        t0   = time.time()
        info = yf.Ticker("AAPL").info
        ms   = int((time.time() - t0) * 1000)
        ok   = bool(info.get("trailingPE") or info.get("forwardPE"))
        return {"status": "ok" if ok else "error", "latency_ms": ms}
    except Exception as exc:
        return {"status": "error", "latency_ms": -1, "error": str(exc)}
