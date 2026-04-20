"""
3-category cross-validation: News · Fundamentals · Technical.
Requires 2/3 categories to confirm Claude's signal direction.
Falls back to original signal when fewer than 2 categories have data.
"""
import os
from dataclasses import dataclass
from typing import List, Optional
from loguru import logger

from config.settings_manager import UserSettingsManager
from config import settings as _app_settings


def _key(env_name: str, fallback: str = "") -> str:
    """Read a key live from os.environ (updated in-memory when user saves Settings)."""
    return os.environ.get(env_name) or fallback
from news.sources import (
    sec_edgar, fred_api,
    alpha_vantage, polygon_api,
    yahoo_technical, fmp_api, tradingview, vix,
)

try:
    from dashboard.log_bus import add_log
except ImportError:
    def add_log(_): pass


@dataclass
class CategoryResult:
    name: str               # "News" | "Fundamentals" | "Technical"
    direction: str          # "bullish" | "bearish" | "neutral" | "unavailable"
    label: str              # human-readable: "6/8 BUY" etc.
    sources: List[dict]     # raw per-source results


@dataclass
class ValidationResult:
    passed: bool
    categories: List[CategoryResult]
    breakdown_text: str         # "News: 6/8 BUY | Fundamentals: 1/2 BUY | Technical: 1/1 SELL → HOLD"
    confidence_penalty: float   # from VIX
    vix_level: Optional[str]
    vix_block: bool
    veto_reason: Optional[str] = None


# ── Helpers ────────────────────────────────────────────────────────────────────

def _majority(sources: List[dict], target: str) -> tuple[str, str]:
    """Return (direction, label) by majority vote among ok sources."""
    ok = [s for s in sources if s.get("ok", False)]
    if not ok:
        return "unavailable", "no data"
    bull = sum(1 for s in ok if s["direction"] == "bullish")
    bear = sum(1 for s in ok if s["direction"] == "bearish")
    total = len(ok)
    if bull > bear:
        direction = "bullish"
        label = f"{bull}/{total} BUY"
    elif bear > bull:
        direction = "bearish"
        label = f"{bear}/{total} SELL"
    else:
        direction = "neutral"
        label = f"{total}/{total} NEUTRAL"
    return direction, label


def _agrees(category_direction: str, target: str) -> bool:
    """Category agrees if it matches target or abstains (neutral)."""
    return category_direction == target or category_direction in ("neutral", "unavailable")


# ── Main ───────────────────────────────────────────────────────────────────────

def validate(
    symbol: str,
    claude_direction: str,
    news_analyses: Optional[List[dict]] = None,
) -> ValidationResult:
    """
    symbol:           ticker (e.g. "AAPL")
    claude_direction: "buy" | "sell" | "hold"
    news_analyses:    raw analysis dicts from NewsAnalyzer (for news category breakdown)
    """
    cfg    = UserSettingsManager().load()
    ds_cfg = cfg.get("data_sources", {})

    _blank = ValidationResult(
        passed=True, categories=[], breakdown_text="",
        confidence_penalty=0.0, vix_level=None, vix_block=False,
    )

    if not ds_cfg.get("enabled", True):
        return _blank

    fmp_key  = _key("FMP_API_KEY",          _app_settings.fmp_api_key)
    fred_key = _key("FRED_API_KEY",         _app_settings.fred_api_key)
    av_key   = _key("ALPHA_VANTAGE_KEY",    _app_settings.alpha_vantage_key)
    poly_key = _key("POLYGON_KEY",          _app_settings.polygon_key)

    target = "bullish" if claude_direction == "buy" else "bearish" if claude_direction == "sell" else "neutral"
    is_crypto = symbol.upper().endswith("-USD")

    # ── VIX (applies globally, not per-category) ──────────────────────────────
    vix_sig = {"level": "unknown", "confidence_penalty": 0.0, "block": False, "ok": False}
    if ds_cfg.get("vix", True):
        vix_sig = vix.get_signal()

    if vix_sig.get("block") and claude_direction != "hold":
        veto = f"VIX {vix_sig.get('vix', '?'):.1f} — extreme fear, all trades blocked"
        logger.info(f"[Aggregator] VIX BLOCK — {symbol}: {veto}")
        add_log(f"VIX block: ${symbol} trade suspended (VIX={vix_sig.get('vix', '?'):.1f})")
        return ValidationResult(
            passed=False, categories=[], breakdown_text=veto,
            confidence_penalty=vix_sig["confidence_penalty"],
            vix_level=vix_sig["level"], vix_block=True, veto_reason=veto,
        )

    # ── CATEGORY 1: News ──────────────────────────────────────────────────────
    news_sources = []

    if news_analyses:
        bull_n = sum(1 for a in news_analyses if a.get("action") == "buy")
        bear_n = sum(1 for a in news_analyses if a.get("action") == "sell")
        total_n = len(news_analyses)
        news_dir = "bullish" if bull_n > bear_n else "bearish" if bear_n > bull_n else "neutral"
        if total_n > 0:
            dominant = max(bull_n, bear_n)
            action_label = "BUY" if bull_n >= bear_n else "SELL"
            news_sources.append({"source": "claude_news", "direction": news_dir,
                                  "ok": True, "reason": f"{dominant}/{total_n} {action_label}"})

    if ds_cfg.get("alpha_vantage", True) and av_key:
        sig = alpha_vantage.get_signal(symbol, av_key)
        news_sources.append({"source": "alpha_vantage", **sig})

    if ds_cfg.get("polygon", True) and poly_key:
        sig = polygon_api.get_signal(symbol, poly_key)
        news_sources.append({"source": "polygon", **sig})

    news_dir, news_label_detail = _majority(news_sources, target)
    # Rebuild label from raw counts for the format "6/8 BUY"
    if news_analyses and news_sources:
        bull_n = sum(1 for a in news_analyses if a.get("action") == "buy")
        bear_n = sum(1 for a in news_analyses if a.get("action") == "sell")
        total_n = len(news_analyses)
        dominant_n = max(bull_n, bear_n)
        action_label = "BUY" if bull_n >= bear_n else "SELL"
        news_label = f"{dominant_n}/{total_n} {action_label}"
    else:
        news_label = news_label_detail

    cat_news = CategoryResult("News", news_dir, news_label, news_sources)

    # ── CATEGORY 2: Fundamentals ──────────────────────────────────────────────
    fund_sources = []

    if ds_cfg.get("fmp", True) and fmp_key:
        sig = fmp_api.get_signal(symbol, fmp_key)
        fund_sources.append({"source": "fmp", **sig})

    if ds_cfg.get("sec_edgar", True) and not is_crypto and claude_direction != "hold":
        sig = sec_edgar.get_signal(symbol)
        fund_sources.append({"source": "sec_edgar", **sig})

    if ds_cfg.get("fred", True) and fred_key and not is_crypto:
        sig = fred_api.get_macro_signal(fred_key)
        fund_sources.append({"source": "fred", **sig})

    fund_dir, fund_label = _majority(fund_sources, target)
    cat_fund = CategoryResult("Fundamentals", fund_dir, fund_label, fund_sources)

    # ── CATEGORY 3: Technical ─────────────────────────────────────────────────
    tech_sources = []

    if ds_cfg.get("yahoo_technical", True):
        sig = yahoo_technical.get_signal(symbol)
        tech_sources.append({"source": "yahoo_technical", **sig})

    if ds_cfg.get("tradingview", True):
        sig = tradingview.get_signal(symbol)
        tech_sources.append({"source": "tradingview", **sig})

    tech_dir, tech_label = _majority(tech_sources, target)
    vix_note = ""
    if vix_sig.get("ok") and vix_sig.get("vix"):
        vix_note = f" (VIX={vix_sig['vix']:.1f})"
    cat_tech = CategoryResult("Technical", tech_dir, tech_label + vix_note, tech_sources)

    categories = [cat_news, cat_fund, cat_tech]

    # ── Cross-validation: require 2/3 categories to agree ────────────────────
    available  = [c for c in categories if c.direction != "unavailable"]
    agreeing   = [c for c in available if _agrees(c.direction, target)]

    passed = True
    veto   = None

    if len(available) >= 2:
        passed = len(agreeing) >= 2
        if not passed:
            disagreeing = [c.name for c in available if not _agrees(c.direction, target)]
            veto = (f"Only {len(agreeing)}/{len(available)} categories agree "
                    f"(blocked by: {', '.join(disagreeing)})")
            logger.info(f"[Aggregator] VETO {symbol}: {veto}")
            add_log(f"Cross-val blocked ${symbol}: {len(agreeing)}/{len(available)} categories confirm")

    # ── Build breakdown text ──────────────────────────────────────────────────
    parts = []
    for c in categories:
        if c.direction == "unavailable":
            parts.append(f"{c.name}: —")
        else:
            arrow = "✓" if _agrees(c.direction, target) else "✗"
            parts.append(f"{c.name}: {c.label} {arrow}")

    final_action = claude_direction.upper() if passed else "HOLD"
    breakdown_text = " | ".join(parts) + f" → {final_action}"

    return ValidationResult(
        passed=passed,
        categories=categories,
        breakdown_text=breakdown_text,
        confidence_penalty=vix_sig.get("confidence_penalty", 0.0),
        vix_level=vix_sig.get("level"),
        vix_block=False,
        veto_reason=veto,
    )
