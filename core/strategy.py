from dataclasses import dataclass, field
from typing import List
from loguru import logger

from config.settings_manager import UserSettingsManager

try:
    from dashboard.log_bus import add_log
except ImportError:
    def add_log(_): pass


@dataclass
class TradeSignal:
    symbol: str
    action: str        # "buy" | "sell" | "hold"
    confidence: float
    reasoning: str
    news_ids: List[str]
    status: str = "executed"  # "executed" | "ignored_low_confidence"


class Strategy:
    """News-sentiment strategy. Thresholds and watchlist read live from user_settings.json."""

    def evaluate(self, symbol: str, analyses: List[dict]) -> TradeSignal:
        if not analyses:
            return TradeSignal(symbol=symbol, action="hold", confidence=0.0,
                               reasoning="No news", news_ids=[], status="executed")

        user_cfg           = UserSettingsManager().load()
        risk               = user_cfg["risk"]
        watchlist          = [s.upper() for s in user_cfg.get("watchlist", [])]
        min_conf_threshold = risk["min_confidence"] / 100.0
        conf_threshold     = float(user_cfg.get("confidence_threshold", min_conf_threshold))

        bullish = [a for a in analyses if a.get("action") == "buy"]
        bearish = [a for a in analyses if a.get("action") == "sell"]

        bull_score = sum(a["confidence"] / 100.0 for a in bullish) / len(analyses)
        bear_score = sum(a["confidence"] / 100.0 for a in bearish) / len(analyses)

        if symbol.upper() in watchlist:
            bull_score = min(bull_score + 0.10, 1.0)
            bear_score = min(bear_score + 0.10, 1.0)

        news_ids = [a["article_id"] for a in analyses if a.get("article_id")]

        def _status(score: float) -> str:
            if score >= conf_threshold:
                return "executed"
            return "ignored_low_confidence"

        if bull_score >= min_conf_threshold and bull_score > bear_score:
            reasoning = f"{len(bullish)}/{len(analyses)} bullish, score {bull_score:.2f}"
            if symbol.upper() in watchlist:
                reasoning += " (+watchlist boost)"
            status = _status(bull_score)
            if status == "executed":
                logger.info(f"BUY signal {symbol}: {reasoning}")
                add_log(f"Signal generated for ${symbol} → BUY ({bull_score:.2f})")
            else:
                logger.info(f"BUY signal {symbol} ignored (conf {bull_score:.2f} < threshold {conf_threshold:.2f})")
                add_log(f"Signal ${symbol} ignored — confidence {bull_score:.2f} below threshold {conf_threshold:.2f}")
            return TradeSignal(symbol=symbol, action="buy", confidence=bull_score,
                               reasoning=reasoning, news_ids=news_ids, status=status)

        if bear_score >= min_conf_threshold and bear_score > bull_score:
            reasoning = f"{len(bearish)}/{len(analyses)} bearish, score {bear_score:.2f}"
            if symbol.upper() in watchlist:
                reasoning += " (+watchlist boost)"
            status = _status(bear_score)
            if status == "executed":
                logger.info(f"SELL signal {symbol}: {reasoning}")
                add_log(f"Signal generated for ${symbol} → SELL ({bear_score:.2f})")
            else:
                logger.info(f"SELL signal {symbol} ignored (conf {bear_score:.2f} < threshold {conf_threshold:.2f})")
                add_log(f"Signal ${symbol} ignored — confidence {bear_score:.2f} below threshold {conf_threshold:.2f}")
            return TradeSignal(symbol=symbol, action="sell", confidence=bear_score,
                               reasoning=reasoning, news_ids=news_ids, status=status)

        reasoning = f"Mixed — bull={bull_score:.2f} bear={bear_score:.2f} threshold={min_conf_threshold:.2f}"
        return TradeSignal(symbol=symbol, action="hold", confidence=0.0,
                           reasoning=reasoning, news_ids=news_ids, status="executed")
