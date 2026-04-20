"""Yahoo Finance technical signals — RSI, momentum, volume surge via yfinance. No API key. Cache 5min."""
import yfinance as yf
import pandas as pd
from loguru import logger

from .cache import cache

_TTL = 300  # 5 min


def get_signal(symbol: str) -> dict:
    """
    Returns {"direction": "bullish"|"bearish"|"neutral", "confidence": 0-1, "reason": str, "ok": bool}
    Uses RSI-14, 5-day momentum, and volume-vs-20d-avg.
    """
    key = f"yf_tech_{symbol}"
    cached = cache.get(key)
    if cached is not None:
        return cached

    try:
        ticker = yf.Ticker(symbol)
        hist   = ticker.history(period="30d", interval="1d", auto_adjust=True)

        if hist.empty or len(hist) < 15:
            result = {"direction": "neutral", "confidence": 0.0,
                      "reason": "Insufficient price history", "ok": True}
            cache.set(key, result, ttl=_TTL)
            return result

        close  = hist["Close"]
        volume = hist["Volume"]

        # RSI-14
        delta = close.diff()
        gain  = delta.clip(lower=0)
        loss  = (-delta).clip(lower=0)
        avg_gain = gain.ewm(com=13, adjust=False).mean()
        avg_loss = loss.ewm(com=13, adjust=False).mean()
        rs  = avg_gain / avg_loss.replace(0, float("nan"))
        rsi = 100 - (100 / (1 + rs))
        rsi_now = float(rsi.iloc[-1])

        # 5-day momentum (%)
        mom5 = float((close.iloc[-1] / close.iloc[-6] - 1) * 100) if len(close) >= 6 else 0.0

        # Volume surge: today vs 20-day avg
        vol_avg = float(volume.iloc[:-1].tail(20).mean()) if len(volume) > 1 else 1.0
        vol_surge = float(volume.iloc[-1]) / vol_avg if vol_avg > 0 else 1.0

        signals = []
        reasons = []

        if rsi_now < 30:
            signals.append(1)
            reasons.append(f"RSI {rsi_now:.1f} (oversold)")
        elif rsi_now > 70:
            signals.append(-1)
            reasons.append(f"RSI {rsi_now:.1f} (overbought)")
        else:
            signals.append(0)
            reasons.append(f"RSI {rsi_now:.1f}")

        if mom5 > 3:
            signals.append(1)
            reasons.append(f"Momentum +{mom5:.1f}%")
        elif mom5 < -3:
            signals.append(-1)
            reasons.append(f"Momentum {mom5:.1f}%")
        else:
            signals.append(0)

        if vol_surge > 1.5:
            signals.append(1 if mom5 >= 0 else -1)
            reasons.append(f"Volume surge {vol_surge:.1f}x")

        score = sum(signals) / len(signals)
        conf  = min(abs(score) * 0.55, 0.75)

        if score > 0.2:
            result = {"direction": "bullish", "confidence": conf,
                      "reason": " | ".join(reasons), "ok": True}
        elif score < -0.2:
            result = {"direction": "bearish", "confidence": conf,
                      "reason": " | ".join(reasons), "ok": True}
        else:
            result = {"direction": "neutral", "confidence": conf,
                      "reason": " | ".join(reasons), "ok": True}

    except Exception as exc:
        logger.warning(f"Yahoo technical signal failed for {symbol}: {exc}")
        result = {"direction": "neutral", "confidence": 0.0, "reason": str(exc), "ok": False}

    cache.set(key, result, ttl=_TTL)
    return result


def health_check() -> dict:
    try:
        import time
        t0   = time.time()
        hist = yf.Ticker("AAPL").history(period="5d", interval="1d")
        ms   = int((time.time() - t0) * 1000)
        return {"status": "ok" if not hist.empty else "error", "latency_ms": ms}
    except Exception as exc:
        return {"status": "error", "latency_ms": -1, "error": str(exc)}
