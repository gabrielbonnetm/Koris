from datetime import datetime, timezone
from loguru import logger

try:
    from dashboard.log_bus import add_log
except ImportError:
    def add_log(_): pass

from news.fetcher import NewsFetcher
from news.analyzer import NewsAnalyzer
from broker.alpaca_client import PaperTradingSimulator
from broker.orders import OrderManager
from broker.portfolio import Portfolio
from database.models import SupabaseRepository
from config.settings_manager import UserSettingsManager
from .strategy import Strategy
from .signal_aggregator import validate as validate_signal

_DEFAULT_WATCHLIST = ["AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "TSLA", "META"]


class TradingEngine:
    def __init__(self):
        self.fetcher   = NewsFetcher()
        self.analyzer  = NewsAnalyzer()
        self.simulator = PaperTradingSimulator()
        self.orders    = OrderManager(self.simulator)
        self.portfolio = Portfolio(self.simulator)
        self.strategy  = Strategy()
        self.repo      = SupabaseRepository()

    def run_cycle(self):
        logger.info("=== Trading cycle start ===")
        add_log("Cycle started — fetching market news...")

        # Always snapshot equity for charting
        try:
            snap = self.portfolio.snapshot()
            self.repo.save_equity_snapshot(snap.equity, snap.cash, snap.day_pnl)
        except Exception as exc:
            logger.warning(f"Equity snapshot failed: {exc}")

        if not self.simulator.is_market_open():
            logger.info("Market closed — skipping trade execution")
            return

        cfg       = UserSettingsManager().load()
        watchlist = [s.upper() for s in cfg.get("watchlist", [])] or _DEFAULT_WATCHLIST
        # TODO: crypto support — filter out *-USD symbols unless cfg["enable_crypto"] is True
        blacklist = {s.upper() for s in cfg.get("blacklist", [])}

        closed = self.simulator.check_stop_losses()
        for order in closed:
            self._persist_trade(order, signal_id=None)

        articles = self.fetcher.fetch_rss(symbols=watchlist)
        if not articles:
            logger.info("No new articles")
            add_log("Cycle complete — no new articles found")
            return

        analyses = self.analyzer.batch_analyze(articles, repo=self.repo)
        self._persist_news(articles, analyses)
        add_log(f"Cycle complete — {self.analyzer.last_new_count} analyzed / {self.analyzer.last_skip_count} skipped")

        by_symbol: dict = {s: [] for s in watchlist}
        for analysis in analyses:
            sym = analysis.get("asset")
            if sym and isinstance(sym, str) and sym.upper() in by_symbol:
                by_symbol[sym.upper()].append(analysis)

        for symbol, symbol_analyses in by_symbol.items():
            if not symbol_analyses:
                continue
            if symbol in blacklist:
                logger.info(f"Skipping {symbol} — on blacklist")
                continue

            signal = self.strategy.evaluate(symbol, symbol_analyses)

            if signal.action in ("buy", "sell") and signal.status == "executed":
                validation = validate_signal(symbol, signal.action, symbol_analyses)

                # Apply VIX confidence penalty before checking thresholds
                if validation.confidence_penalty > 0:
                    signal.confidence = max(0.0, signal.confidence - validation.confidence_penalty)
                    signal.reasoning += f" | VIX-{validation.vix_level}: -{validation.confidence_penalty*100:.0f}% conf"

                if not validation.passed:
                    signal.status     = "ignored_cross_validation"
                    signal.reasoning  = validation.breakdown_text
                else:
                    signal.reasoning  = validation.breakdown_text

            saved_signal = self._persist_signal(signal)

            if signal.action == "buy" and signal.status == "executed":
                self._execute_buy(symbol, signal, saved_signal.get("id"))
            elif signal.action == "sell" and signal.status == "executed":
                self._execute_sell(symbol, signal, saved_signal.get("id"))

        logger.info("=== Trading cycle complete ===")

    def _execute_buy(self, symbol: str, signal, signal_id):
        # TODO: crypto support — route crypto symbols to a separate crypto broker client
        risk = UserSettingsManager().load()["risk"]
        snap = self.portfolio.snapshot()
        max_position_value = snap.equity * (risk["max_position_pct"] / 100.0)

        existing = self.portfolio.position_value(symbol)
        if existing >= max_position_value:
            logger.info(f"Already at max position for {symbol} ({existing:.0f} >= {max_position_value:.0f})")
            return
        try:
            order = self.orders.buy(symbol, confidence=signal.confidence)
            if order:
                self._persist_trade(order, signal_id)
        except Exception:
            pass

    def _execute_sell(self, symbol: str, signal, signal_id):
        if self.portfolio.position_value(symbol) <= 0:
            logger.info(f"No position to sell for {symbol}")
            return
        try:
            order = self.orders.close_position(symbol)
            if order:
                self._persist_trade(order, signal_id)
        except Exception:
            pass

    def _persist_news(self, articles: list, analyses: list) -> None:
        analysis_by_id = {a["article_id"]: a for a in analyses}
        for article in articles:
            analysis = analysis_by_id.get(article["id"], {})
            item = {
                "title":     article["title"],
                "source":    article["source"],
                "asset":     analysis.get("asset") or "",
                "action":    analysis.get("action", "hold"),
                "confidence":analysis.get("confidence", 0),
                "reason":    analysis.get("reason", ""),
                "is_fake":   analysis.get("is_fake", False),
                "confirmed": False,
            }
            try:
                self.repo.save_news(item)
            except Exception as exc:
                logger.warning(f"Failed to save news '{article['title'][:40]}': {exc}")

    def _persist_signal(self, signal) -> dict:
        data = {
            "asset":      signal.symbol,
            "action":     signal.action,
            "confidence": signal.confidence,
            "sources":    [],
            "news_ids":   [],
            "status":     signal.status,
        }
        try:
            return self.repo.save_signal(data)
        except Exception as exc:
            logger.warning(f"Failed to save signal {signal.symbol}: {exc}")
            return {}

    def _persist_trade(self, order: dict, signal_id) -> None:
        trade = {
            "symbol":     order["symbol"],
            "side":       order["side"],
            "qty":        float(order.get("qty") or 0),
            "price":      order.get("price"),
            "confidence": order.get("confidence"),
            "signal_id":  signal_id,
            "pnl":        None,
        }
        try:
            self.repo.save_trade(trade)
        except Exception as exc:
            logger.warning(f"Failed to save trade {order.get('symbol')}: {exc}")
