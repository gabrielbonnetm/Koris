from datetime import date, datetime, timezone, timedelta
from difflib import SequenceMatcher
from typing import Optional
from loguru import logger
from .connection import get_client

NEWS_TABLE          = "news_analysis"
SIGNALS_TABLE       = "signals"
TRADES_TABLE        = "trades"
SOURCE_SCORES_TABLE = "source_scores"
EQUITY_TABLE        = "equity_snapshots"


class SupabaseRepository:
    def __init__(self):
        self._client = get_client()

    # ── Write ──────────────────────────────────────────────────────────────

    def save_news(self, item: dict) -> dict:
        res = self._client.table(NEWS_TABLE).insert(item).execute()
        return res.data[0] if res.data else {}

    def save_signal(self, signal: dict) -> dict:
        try:
            res = self._client.table(SIGNALS_TABLE).insert(signal).execute()
            return res.data[0] if res.data else {}
        except Exception:
            # Fallback: drop status column if it doesn't exist yet in the schema
            signal_copy = {k: v for k, v in signal.items() if k != "status"}
            try:
                res = self._client.table(SIGNALS_TABLE).insert(signal_copy).execute()
                return res.data[0] if res.data else {}
            except Exception as exc:
                logger.warning(f"Failed to save signal: {exc}")
                return {}

    def save_trade(self, trade: dict) -> dict:
        res = self._client.table(TRADES_TABLE).insert(trade).execute()
        return res.data[0] if res.data else {}

    def save_equity_snapshot(self, portfolio_value: float, cash: float, daily_pnl: float) -> dict:
        res = self._client.table(EQUITY_TABLE).insert({
            "portfolio_value": portfolio_value,
            "cash": cash,
            "daily_pnl": daily_pnl,
        }).execute()
        return res.data[0] if res.data else {}

    # ── Read ───────────────────────────────────────────────────────────────

    def get_today_news(self) -> list:
        today = date.today().isoformat()
        res = (
            self._client.table(NEWS_TABLE)
            .select("*")
            .gte("created_at", today)
            .order("created_at", desc=True)
            .execute()
        )
        return res.data or []

    def get_today_trades(self) -> list:
        today = date.today().isoformat()
        res = (
            self._client.table(TRADES_TABLE)
            .select("*")
            .gte("created_at", today)
            .order("created_at", desc=True)
            .execute()
        )
        return res.data or []

    def get_recent_trades(self, limit: int = 50) -> list:
        res = (
            self._client.table(TRADES_TABLE)
            .select("*")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return res.data or []

    def get_all_trades(self) -> list:
        res = (
            self._client.table(TRADES_TABLE)
            .select("*")
            .order("created_at", desc=False)
            .execute()
        )
        return res.data or []

    def get_ignored_signals(self, limit: int = 50) -> list:
        try:
            res = (
                self._client.table(SIGNALS_TABLE)
                .select("*")
                .eq("status", "ignored_low_confidence")
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            return res.data or []
        except Exception:
            return []

    def get_today_ignored_signals_count(self) -> int:
        try:
            today = date.today().isoformat()
            res = (
                self._client.table(SIGNALS_TABLE)
                .select("id")
                .eq("status", "ignored_low_confidence")
                .gte("created_at", today)
                .execute()
            )
            return len(res.data or [])
        except Exception:
            return 0

    def get_today_executed_signals_count(self) -> int:
        try:
            today = date.today().isoformat()
            res = (
                self._client.table(SIGNALS_TABLE)
                .select("id")
                .eq("status", "executed")
                .gte("created_at", today)
                .execute()
            )
            return len(res.data or [])
        except Exception:
            return 0

    def get_recent_signals(self, limit: int = 50) -> list:
        res = (
            self._client.table(SIGNALS_TABLE)
            .select("*")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return res.data or []

    def get_recent_news(self, limit: int = 50) -> list:
        res = (
            self._client.table(NEWS_TABLE)
            .select("*")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return res.data or []

    def get_equity_history(self, days: int = 30) -> list:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        res = (
            self._client.table(EQUITY_TABLE)
            .select("*")
            .gte("recorded_at", since)
            .order("recorded_at", desc=False)
            .execute()
        )
        return res.data or []

    def get_source_scores(self) -> list:
        res = self._client.table(SOURCE_SCORES_TABLE).select("*").execute()
        return res.data or []

    def check_duplicate(self, title: str, ticker: Optional[str] = None) -> bool:
        """Return True if a similar article is already in the DB within the last 2 hours.

        Checks (any match = duplicate):
        1. Title similarity > 85% against recent entries
        2. Same ticker already stored within the last 2 hours
        URL dedup within a session is handled by NewsFetcher._seen_ids.
        """
        since = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        try:
            res = (
                self._client.table(NEWS_TABLE)
                .select("title,asset")
                .gte("created_at", since)
                .execute()
            )
            recent = res.data or []
        except Exception:
            return False

        if not recent:
            return False

        title_clean = title.lower().strip()
        for row in recent:
            existing_title = (row.get("title") or "").lower().strip()
            if existing_title and SequenceMatcher(None, title_clean, existing_title).ratio() > 0.85:
                return True
            if ticker and row.get("asset") == ticker:
                return True
        return False

    # ── Update ─────────────────────────────────────────────────────────────

    def update_source_score(self, source: str, profitable: bool) -> None:
        existing = (
            self._client.table(SOURCE_SCORES_TABLE)
            .select("*")
            .eq("source", source)
            .execute()
        )
        if existing.data:
            row = existing.data[0]
            total = row["total_trades"] + 1
            wins = row["profitable_trades"] + (1 if profitable else 0)
            new_score = round((wins / total) * 100, 2)
            self._client.table(SOURCE_SCORES_TABLE).update(
                {
                    "total_trades": total,
                    "profitable_trades": wins,
                    "score": new_score,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            ).eq("source", source).execute()
        else:
            self._client.table(SOURCE_SCORES_TABLE).insert(
                {
                    "source": source,
                    "score": 100.0 if profitable else 0.0,
                    "total_trades": 1,
                    "profitable_trades": 1 if profitable else 0,
                }
            ).execute()
        logger.debug(f"Source score updated: {source} profitable={profitable}")
