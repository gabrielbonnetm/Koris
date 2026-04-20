from .connection import get_client
from .models import SupabaseRepository, NEWS_TABLE, SIGNALS_TABLE, TRADES_TABLE, SOURCE_SCORES_TABLE

__all__ = [
    "get_client",
    "SupabaseRepository",
    "NEWS_TABLE",
    "SIGNALS_TABLE",
    "TRADES_TABLE",
    "SOURCE_SCORES_TABLE",
]
