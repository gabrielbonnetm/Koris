from typing import Optional
from .alpaca_client import PaperTradingSimulator

try:
    from dashboard.log_bus import add_log
except ImportError:
    def add_log(_): pass


class OrderManager:
    def __init__(self, simulator: PaperTradingSimulator):
        self._sim = simulator

    def buy(self, symbol: str, notional: Optional[float] = None,
            qty: Optional[float] = None, confidence: float = 0.0):
        order = self._sim.place_order(symbol, "buy", confidence=confidence)
        if order:
            price = order.get("price") or 0
            add_log(f"Trade executed: BUY {order.get('qty', '?')} ${symbol} @ ${price:.2f}")
        return order

    def sell(self, symbol: str, notional: Optional[float] = None,
             qty: Optional[float] = None, confidence: float = 0.0):
        order = self._sim.place_order(symbol, "sell", confidence=confidence)
        if order:
            price = order.get("price") or 0
            add_log(f"Trade executed: SELL {order.get('qty', '?')} ${symbol} @ ${price:.2f}")
        return order

    def close_position(self, symbol: str):
        order = self._sim.place_order(symbol, "sell", confidence=1.0)
        if order:
            price = order.get("price") or 0
            add_log(f"Trade executed: SELL {order.get('qty', '?')} ${symbol} @ ${price:.2f}")
        return order
