import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional
from uuid import uuid4
from zoneinfo import ZoneInfo

from config.settings_manager import UserSettingsManager

import yfinance as yf
from loguru import logger

_ET = ZoneInfo("America/New_York")

_INITIAL_STATE = {
    "cash": 100000.0,
    "portfolio_value": 100000.0,
    "positions": {},
    "daily_trades": [],
    "daily_pnl": 0.0,
}


class PaperTradingSimulator:
    STATE_FILE = Path(__file__).parent / "paper_account.json"

    # ── State I/O ──────────────────────────────────────────────────────────

    def _load(self) -> dict:
        if not self.STATE_FILE.exists():
            self._save(_INITIAL_STATE.copy())
        with open(self.STATE_FILE) as f:
            return json.load(f)

    def _save(self, state: dict) -> None:
        with open(self.STATE_FILE, "w") as f:
            json.dump(state, f, indent=2, default=str)

    # ── Market clock ───────────────────────────────────────────────────────

    def is_market_open(self) -> bool:
        try:
            th  = UserSettingsManager().load().get("trading_hours", {})
            sh, sm = map(int, th.get("start", "09:30").split(":"))
            eh, em = map(int, th.get("end",   "16:00").split(":"))
            tz = ZoneInfo(th.get("timezone", "America/New_York"))
        except Exception:
            sh, sm, eh, em, tz = 9, 30, 16, 0, _ET

        now = datetime.now(tz)
        if now.weekday() >= 5:
            return False
        open_ = now.replace(hour=sh, minute=sm, second=0, microsecond=0)
        close = now.replace(hour=eh, minute=em, second=0, microsecond=0)
        return open_ <= now < close

    def reset_capital(self, amount: float) -> None:
        state = {
            "cash":           amount,
            "portfolio_value":amount,
            "positions":      {},
            "daily_trades":   [],
            "daily_pnl":      0.0,
        }
        self._save(state)
        logger.info(f"Paper account reset with ${amount:,.0f} capital")

    # ── Price ──────────────────────────────────────────────────────────────

    def get_current_price(self, symbol: str) -> float:
        return yf.Ticker(symbol).fast_info.last_price

    # ── Account / positions ────────────────────────────────────────────────

    def get_account(self) -> dict:
        state = self._load()
        return {
            "buying_power": state["cash"],
            "portfolio_value": state["portfolio_value"],
            "daily_pnl": state["daily_pnl"],
        }

    def get_positions(self) -> list:
        state = self._load()
        result = []
        for symbol, pos in state["positions"].items():
            try:
                price = self.get_current_price(symbol)
                market_value = pos["qty"] * price
                unrealized_pl = (price - pos["avg_price"]) * pos["qty"]
                unrealized_plpc = (price - pos["avg_price"]) / pos["avg_price"] * 100
            except Exception:
                price = pos["avg_price"]
                market_value = pos["qty"] * price
                unrealized_pl = 0.0
                unrealized_plpc = 0.0
            result.append({
                "symbol": symbol,
                "qty": pos["qty"],
                "avg_price": pos["avg_price"],
                "current_price": price,
                "market_value": market_value,
                "unrealized_pl": unrealized_pl,
                "unrealized_plpc": unrealized_plpc,
            })
        return result

    # ── Orders ─────────────────────────────────────────────────────────────

    def place_order(self, symbol: str, action: str, confidence: float = 0.0) -> Optional[dict]:
        state = self._load()
        price = self.get_current_price(symbol)
        portfolio_value = state["portfolio_value"]

        risk = UserSettingsManager().load()["risk"]
        max_position_pct = risk["max_position_pct"] / 100.0
        max_daily_trades = risk["max_daily_trades"]
        daily_loss_limit = risk["daily_loss_limit_pct"] / 100.0

        qty = int((portfolio_value * max_position_pct) / price)
        if qty < 1:
            logger.info(f"Order skipped — qty < 1 for {symbol} at ${price:.2f}")
            return None

        today = date.today().isoformat()
        today_trades = [t for t in state["daily_trades"] if str(t["timestamp"]).startswith(today)]
        if len(today_trades) >= max_daily_trades:
            logger.info(f"Max daily trades ({max_daily_trades}) reached — order skipped")
            return None
        if state["daily_pnl"] < -(portfolio_value * daily_loss_limit):
            logger.info(f"Daily loss limit (-{risk['daily_loss_limit_pct']}%) reached — order skipped")
            return None

        action = action.lower()
        order = {
            "id": str(uuid4()),
            "symbol": symbol,
            "side": action,
            "qty": qty,
            "price": price,
            "confidence": confidence,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        if action == "buy":
            cost = qty * price
            if cost > state["cash"]:
                logger.info(f"Insufficient cash (${state['cash']:.0f}) for {symbol} buy (${cost:.0f})")
                return None
            state["cash"] -= cost
            if symbol in state["positions"]:
                pos = state["positions"][symbol]
                total_qty = pos["qty"] + qty
                avg_price = (pos["qty"] * pos["avg_price"] + qty * price) / total_qty
                state["positions"][symbol] = {"qty": total_qty, "avg_price": avg_price}
            else:
                state["positions"][symbol] = {"qty": qty, "avg_price": price}

        elif action == "sell":
            if symbol not in state["positions"]:
                logger.info(f"No position to sell for {symbol}")
                return None
            pos = state["positions"][symbol]
            order["qty"] = pos["qty"]
            proceeds = pos["qty"] * price
            pnl = (price - pos["avg_price"]) * pos["qty"]
            state["cash"] += proceeds
            state["daily_pnl"] += pnl
            del state["positions"][symbol]

        state["daily_trades"].append(order)

        # Recompute portfolio value (best-effort; skip positions that fail)
        pos_value = 0.0
        for sym, p in state["positions"].items():
            try:
                pos_value += p["qty"] * self.get_current_price(sym)
            except Exception:
                pos_value += p["qty"] * p["avg_price"]
        state["portfolio_value"] = state["cash"] + pos_value

        self._save(state)
        logger.info(f"Paper order: {action.upper()} {order['qty']} {symbol} @ ${price:.2f}")
        return order

    # ── Stop losses ────────────────────────────────────────────────────────

    def check_stop_losses(self) -> list:
        state = self._load()
        closed = []
        stop_loss_pct = UserSettingsManager().load()["risk"]["stop_loss_pct"] / 100.0
        for symbol, pos in list(state["positions"].items()):
            try:
                price = self.get_current_price(symbol)
                change = (price - pos["avg_price"]) / pos["avg_price"]
                if change < -stop_loss_pct:
                    order = self.place_order(symbol, "sell", confidence=1.0)
                    if order:
                        closed.append({"symbol": symbol, "reason": "stop_loss", **order})
                        logger.info(f"Stop-loss triggered: {symbol} change={change:.2%}")
            except Exception as exc:
                logger.warning(f"Stop-loss check failed for {symbol}: {exc}")
        return closed

    # ── Daily helpers ──────────────────────────────────────────────────────

    def get_daily_trades(self) -> list:
        state = self._load()
        today = date.today().isoformat()
        return [t for t in state["daily_trades"] if str(t["timestamp"]).startswith(today)]

    def reset_daily_stats(self) -> None:
        state = self._load()
        state["daily_trades"] = []
        state["daily_pnl"] = 0.0
        self._save(state)
        logger.info("Daily stats reset")
