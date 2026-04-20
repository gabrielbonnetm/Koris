import json
from pathlib import Path
from typing import Any

_SETTINGS_FILE = Path(__file__).parent / "user_settings.json"

RISK_PROFILES = {
    "conservative": {
        "max_position_pct":     0.5,
        "max_daily_trades":     2,
        "stop_loss_pct":        1.0,
        "daily_loss_limit_pct": 1.5,
        "min_confidence":       80,
    },
    "moderate": {
        "max_position_pct":     1.0,
        "max_daily_trades":     3,
        "stop_loss_pct":        1.5,
        "daily_loss_limit_pct": 2.0,
        "min_confidence":       65,
    },
    "aggressive": {
        "max_position_pct":     3.0,
        "max_daily_trades":     8,
        "stop_loss_pct":        3.0,
        "daily_loss_limit_pct": 5.0,
        "min_confidence":       55,
    },
}

_DEFAULTS = {
    "risk": {
        "max_position_pct":     1.0,
        "max_daily_trades":     3,
        "stop_loss_pct":        1.5,
        "daily_loss_limit_pct": 2.0,
        "min_confidence":       65,
    },
    "markets": {
        "stocks": True,
        "crypto": False,
        "etfs":   True,
        "forex":  False,
    },
    "sources": {
        "reuters":         True,
        "financial_times": True,
        "cnbc":            True,
        "yahoo_finance":   True,
        "marketwatch":     True,
        "investing_com":   True,
        "seeking_alpha":   True,
        "nasdaq_news":     True,
    },
    "notifications": {
        "trade_executed": False,
        "daily_summary":  False,
    },
    "watchlist":  ["AAPL", "TSLA", "MSFT", "NVDA", "BTC-USD"],
    "blacklist":  [],
    "trading_hours": {
        "start":    "09:30",
        "end":      "16:00",
        "timezone": "America/New_York",
    },
    "initial_capital":      100000,
    "risk_profile":         "moderate",
    "confidence_threshold": 0.65,
    "enable_crypto": False,  # TODO: crypto support — enable when crypto order flow is implemented
    "onboarding_completed": False,
    "user_name":            "",
    "user_email":           "",
    "data_sources": {
        "enabled":                    True,
        "cross_validation_threshold": 0.6,
        # Fundamentals
        "fmp":                        True,
        "sec_edgar":                  True,
        "fred":                       True,
        # News/sentiment
        "alpha_vantage":              True,
        "polygon":                    True,
        # Technical
        "yahoo_technical":            True,
        "tradingview":                True,
        "vix":                        True,
        # API keys are stored in .env — NOT here
    },
}

_VALIDATION = {
    "risk.max_position_pct":     (0.1,  10.0),
    "risk.max_daily_trades":     (1,    20),
    "risk.stop_loss_pct":        (0.5,  10.0),
    "risk.daily_loss_limit_pct": (0.5,  20.0),
    "risk.min_confidence":       (50,   95),
    "confidence_threshold":      (0.50, 0.95),
}


class UserSettingsManager:
    def load(self) -> dict:
        if not _SETTINGS_FILE.exists():
            self.save(_DEFAULTS)
        with open(_SETTINGS_FILE) as f:
            return json.load(f)

    def save(self, data: dict) -> None:
        errors = self._validate(data)
        if errors:
            raise ValueError(f"Validation errors: {errors}")
        with open(_SETTINGS_FILE, "w") as f:
            json.dump(data, f, indent=2)

    def get(self, key_path: str) -> Any:
        parts = key_path.split(".")
        node = self.load()
        for part in parts:
            if not isinstance(node, dict) or part not in node:
                raise KeyError(f"Key not found: {key_path!r}")
            node = node[part]
        return node

    def apply_risk_profile(self, profile_name: str) -> None:
        if profile_name not in RISK_PROFILES:
            raise ValueError(f"Unknown risk profile: {profile_name!r}")
        data = self.load()
        data["risk"] = dict(RISK_PROFILES[profile_name])
        data["risk_profile"] = profile_name
        self.save(data)

    def _validate(self, data: dict) -> list:
        errors = []
        for path, (lo, hi) in _VALIDATION.items():
            try:
                value = _nested_get(data, path)
                if not (lo <= value <= hi):
                    errors.append(f"{path} must be between {lo} and {hi}, got {value}")
            except (KeyError, TypeError):
                pass
        return errors


def _nested_get(data: dict, key_path: str) -> Any:
    node = data
    for part in key_path.split("."):
        node = node[part]
    return node
