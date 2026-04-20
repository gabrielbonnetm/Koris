from collections import defaultdict
from typing import List, Optional

_NO_DATA = {
    "no_data": True,
    "total_trades": 0,
    "winning_trades": 0,
    "losing_trades": 0,
    "win_rate": 0.0,
    "total_pnl": 0.0,
    "best_trade": None,
    "worst_trade": None,
    "avg_win": 0.0,
    "avg_loss": 0.0,
    "profit_factor": 0.0,
    "best_performing_asset": None,
    "most_traded_asset": None,
    "avg_confidence": 0.0,
    "trades_by_day": {},
    "asset_stats": [],
}


class PerformanceAnalytics:
    def calculate(self, trades: List[dict]) -> dict:
        if not trades:
            return dict(_NO_DATA)

        pnl_trades = [t for t in trades if t.get("pnl") is not None]
        wins   = [t for t in pnl_trades if (t.get("pnl") or 0) > 0]
        losses = [t for t in pnl_trades if (t.get("pnl") or 0) <= 0]

        total_trades    = len(trades)
        winning_trades  = len(wins)
        losing_trades   = len(losses)
        win_rate        = (winning_trades / len(pnl_trades) * 100) if pnl_trades else 0.0
        total_pnl       = sum(t.get("pnl", 0) or 0 for t in pnl_trades)
        gross_profit    = sum(t.get("pnl", 0) or 0 for t in wins)
        gross_loss      = abs(sum(t.get("pnl", 0) or 0 for t in losses))
        profit_factor   = (gross_profit / gross_loss) if gross_loss > 0 else 0.0
        avg_win         = (gross_profit / winning_trades) if winning_trades > 0 else 0.0
        avg_loss        = (gross_loss  / losing_trades)  if losing_trades  > 0 else 0.0

        best_trade  = max(pnl_trades, key=lambda t: t.get("pnl") or 0, default=None)
        worst_trade = min(pnl_trades, key=lambda t: t.get("pnl") or 0, default=None)

        # Per-asset stats
        asset_pnl   = defaultdict(float)
        asset_count = defaultdict(int)
        asset_wins  = defaultdict(int)
        for t in trades:
            sym = t.get("symbol") or ""
            if not sym:
                continue
            asset_count[sym] += 1
            pnl = t.get("pnl")
            if pnl is not None:
                asset_pnl[sym] += pnl
                if pnl > 0:
                    asset_wins[sym] += 1

        best_performing_asset = max(asset_pnl, key=asset_pnl.get) if asset_pnl else None
        most_traded_asset     = max(asset_count, key=asset_count.get) if asset_count else None

        asset_stats = sorted(
            [
                {
                    "symbol":    sym,
                    "trades":    asset_count[sym],
                    "win_rate":  round(asset_wins[sym] / asset_count[sym] * 100, 1),
                    "total_pnl": round(asset_pnl.get(sym, 0.0), 2),
                }
                for sym in asset_count
            ],
            key=lambda x: x["total_pnl"],
            reverse=True,
        )[:5]

        # Confidence average
        conf_vals = [t["confidence"] for t in trades if t.get("confidence") is not None]
        avg_confidence = sum(conf_vals) / len(conf_vals) if conf_vals else 0.0

        # Trades per day
        trades_by_day: dict = defaultdict(int)
        for t in trades:
            dt = str(t.get("created_at") or "")
            if dt:
                trades_by_day[dt[:10]] += 1

        def _info(t: Optional[dict]) -> Optional[dict]:
            if not t:
                return None
            return {
                "symbol": t.get("symbol", ""),
                "pnl":    round(t.get("pnl") or 0, 2),
                "date":   str(t.get("created_at") or "")[:10],
            }

        return {
            "no_data":               False,
            "total_trades":          total_trades,
            "winning_trades":        winning_trades,
            "losing_trades":         losing_trades,
            "win_rate":              round(win_rate, 1),
            "total_pnl":             round(total_pnl, 2),
            "best_trade":            _info(best_trade),
            "worst_trade":           _info(worst_trade),
            "avg_win":               round(avg_win, 2),
            "avg_loss":              round(avg_loss, 2),
            "profit_factor":         round(profit_factor, 2),
            "best_performing_asset": best_performing_asset,
            "most_traded_asset":     most_traded_asset,
            "avg_confidence":        round(avg_confidence, 1),
            "trades_by_day":         dict(trades_by_day),
            "asset_stats":           asset_stats,
        }
