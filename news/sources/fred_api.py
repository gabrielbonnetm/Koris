"""FRED (Federal Reserve Economic Data) — macro context. Free API key, cache 6h."""
from typing import Optional
import requests
from loguru import logger

from .cache import cache

_BASE = "https://api.stlouisfed.org/fred/series/observations"
_TTL  = 21600  # 6 hours


def _latest_value(series_id: str, api_key: str) -> Optional[float]:
    key = f"fred_{series_id}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        r = requests.get(_BASE, params={
            "series_id":      series_id,
            "api_key":        api_key,
            "file_type":      "json",
            "sort_order":     "desc",
            "limit":          2,
            "observation_start": "2020-01-01",
        }, timeout=6)
        r.raise_for_status()
        obs = [o for o in r.json().get("observations", []) if o["value"] != "."]
        val = float(obs[0]["value"]) if obs else None
        cache.set(key, val, ttl=_TTL)
        return val
    except Exception:
        return None


def get_macro_signal(api_key: str) -> dict:
    """
    Returns {"direction": "bullish"|"bearish"|"neutral", "confidence": 0-1, "reason": str, "ok": bool}
    Uses GDP growth, unemployment, and 10Y-2Y yield spread as macro regime signal.
    """
    if not api_key:
        return {"direction": "neutral", "confidence": 0.0, "reason": "No FRED API key", "ok": False}

    cache_key = "fred_macro_signal"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        # Real GDP growth rate (quarterly, annualized)
        gdp = _latest_value("A191RL1Q225SBEA", api_key)
        # Unemployment rate
        unemp = _latest_value("UNRATE", api_key)
        # 10Y-2Y yield spread (recession indicator when negative)
        t10y2y = _latest_value("T10Y2Y", api_key)

        signals = []
        reasons = []

        if gdp is not None:
            if gdp >= 2.0:
                signals.append(1)
                reasons.append(f"GDP growth {gdp:.1f}%")
            elif gdp < 0:
                signals.append(-1)
                reasons.append(f"GDP contraction {gdp:.1f}%")
            else:
                signals.append(0)
                reasons.append(f"GDP growth {gdp:.1f}% (weak)")

        if unemp is not None:
            if unemp <= 4.5:
                signals.append(1)
                reasons.append(f"Unemployment {unemp:.1f}% (healthy)")
            elif unemp >= 6.0:
                signals.append(-1)
                reasons.append(f"Unemployment {unemp:.1f}% (high)")
            else:
                signals.append(0)

        if t10y2y is not None:
            if t10y2y > 0.5:
                signals.append(1)
                reasons.append(f"Yield spread +{t10y2y:.2f}% (normal)")
            elif t10y2y < 0:
                signals.append(-1)
                reasons.append(f"Yield curve inverted ({t10y2y:.2f}%)")
            else:
                signals.append(0)

        if not signals:
            result = {"direction": "neutral", "confidence": 0.0, "reason": "No FRED data available", "ok": True}
        else:
            score = sum(signals) / len(signals)
            conf  = min(abs(score) * 0.4, 0.5)
            direction = "bullish" if score > 0.1 else "bearish" if score < -0.1 else "neutral"
            result = {"direction": direction, "confidence": conf,
                      "reason": " | ".join(reasons), "ok": True}

    except Exception as exc:
        logger.warning(f"FRED macro signal failed: {exc}")
        result = {"direction": "neutral", "confidence": 0.0, "reason": str(exc), "ok": False}

    cache.set(cache_key, result, ttl=_TTL)
    return result


def health_check(api_key: str) -> dict:
    if not api_key:
        return {"status": "unconfigured", "latency_ms": -1}
    try:
        r = requests.get(_BASE, params={
            "series_id": "UNRATE", "api_key": api_key,
            "file_type": "json", "limit": 1,
        }, timeout=5)
        return {"status": "ok" if r.ok else "error", "latency_ms": int(r.elapsed.total_seconds() * 1000)}
    except Exception as exc:
        return {"status": "error", "latency_ms": -1, "error": str(exc)}
