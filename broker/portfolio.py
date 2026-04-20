from dataclasses import dataclass
from .alpaca_client import PaperTradingSimulator


@dataclass
class PortfolioSnapshot:
    equity: float
    cash: float
    buying_power: float
    day_pnl: float
    day_pnl_pct: float
    positions: list


class Portfolio:
    def __init__(self, simulator: PaperTradingSimulator):
        self._sim = simulator

    def snapshot(self) -> PortfolioSnapshot:
        account = self._sim.get_account()
        positions = self._sim.get_positions()
        equity = account["portfolio_value"]
        cash = account["buying_power"]
        day_pnl = account["daily_pnl"]
        day_pnl_pct = (day_pnl / equity * 100) if equity else 0.0
        return PortfolioSnapshot(
            equity=equity,
            cash=cash,
            buying_power=cash,
            day_pnl=day_pnl,
            day_pnl_pct=day_pnl_pct,
            positions=positions,
        )

    def position_value(self, symbol: str) -> float:
        for p in self._sim.get_positions():
            if p["symbol"] == symbol:
                return p["market_value"]
        return 0.0
