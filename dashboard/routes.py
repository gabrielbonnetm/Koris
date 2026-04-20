import asyncio
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates

from database.models import SupabaseRepository
from broker.alpaca_client import PaperTradingSimulator
from broker.portfolio import Portfolio
from config.settings_manager import UserSettingsManager, RISK_PROFILES
from config import settings as app_settings
from core.analytics import PerformanceAnalytics
from dashboard.log_bus import add_log, get_entries

router    = APIRouter()
templates = Jinja2Templates(directory="dashboard/templates")

_ENV_PATH = Path(".env")
_KEY_FIELDS = {
    "fred_api_key":       "FRED_API_KEY",
    "alpha_vantage_key":  "ALPHA_VANTAGE_KEY",
    "polygon_key":        "POLYGON_KEY",
    "fmp_api_key":        "FMP_API_KEY",
}


def _mask_key(key: str) -> str:
    """Return masked representation: ••••••••1692  (last 4 visible)."""
    if not key:
        return ""
    tail = key[-4:] if len(key) >= 4 else key
    return "•" * max(4, len(key) - 4) + tail


def _set_env_key(env_name: str, value: str) -> None:
    """Write/update a key in .env and in os.environ (takes effect immediately)."""
    lines = _ENV_PATH.read_text().splitlines(keepends=True) if _ENV_PATH.exists() else []
    prefix = f"{env_name}="
    updated = False
    for i, line in enumerate(lines):
        if line.startswith(prefix):
            lines[i] = f"{prefix}{value}\n"
            updated = True
            break
    if not updated:
        lines.append(f"\n{prefix}{value}\n")
    _ENV_PATH.write_text("".join(lines))
    os.environ[env_name] = value  # update in-memory immediately


def _repo() -> SupabaseRepository:
    return SupabaseRepository()


# ── Pages ───────────────────────────────────────────────────────────────────

@router.get("/onboarding", response_class=HTMLResponse)
def onboarding(request: Request):
    return templates.TemplateResponse("onboarding.html", {"request": request})


@router.get("/", response_class=HTMLResponse)
def index(request: Request):
    # Redirect to onboarding if not completed
    try:
        cfg = UserSettingsManager().load()
        if not cfg.get("onboarding_completed", False):
            return RedirectResponse(url="/onboarding")
    except Exception:
        pass

    repo = _repo()
    recent_trades  = repo.get_recent_trades(limit=20)
    recent_signals = repo.get_recent_signals(limit=20)
    recent_news    = repo.get_recent_news(limit=30)

    try:
        simulator = PaperTradingSimulator()
        portfolio = Portfolio(simulator)
        snapshot  = portfolio.snapshot()
        positions = snapshot.positions
        equity    = snapshot.equity
        cash      = snapshot.cash
        day_pnl   = snapshot.day_pnl
        day_pnl_pct = snapshot.day_pnl_pct
    except Exception:
        snapshot  = None
        positions = []
        equity = cash = day_pnl = day_pnl_pct = 0.0

    return templates.TemplateResponse("index.html", {
        "request":     request,
        "trades":      recent_trades,
        "signals":     recent_signals,
        "news":        recent_news,
        "snapshot":    snapshot,
        "positions":   positions,
        "equity":      equity,
        "cash":        cash,
        "day_pnl":     day_pnl,
        "day_pnl_pct": day_pnl_pct,
    })


# ── Onboarding ──────────────────────────────────────────────────────────────

@router.post("/api/onboarding")
async def api_onboarding(request: Request):
    try:
        body = await request.json()
        mgr  = UserSettingsManager()
        data = mgr.load()

        data["user_name"]  = str(body.get("user_name", "")).strip()
        data["user_email"] = str(body.get("user_email", "")).strip()
        data["initial_capital"]      = float(body.get("initial_balance", 100000))
        data["confidence_threshold"] = float(body.get("confidence_threshold", 0.65))
        data["onboarding_completed"] = True

        risk_profile = body.get("risk_profile", "moderate")
        if risk_profile in RISK_PROFILES:
            data["risk"]         = dict(RISK_PROFILES[risk_profile])
            data["risk_profile"] = risk_profile

        mgr.save(data)
        PaperTradingSimulator().reset_capital(data["initial_capital"])

        add_log(f"Onboarding complete — welcome, {data['user_name'] or 'trader'}!")
        return {"success": True}
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc))


# ── Data endpoints ──────────────────────────────────────────────────────────

@router.get("/api/trades")
def api_trades():
    return _repo().get_recent_trades(limit=50)


@router.get("/api/signals")
def api_signals():
    return _repo().get_recent_signals(limit=50)


@router.get("/api/signals/ignored")
def api_ignored_signals():
    try:
        repo    = _repo()
        ignored = repo.get_ignored_signals(limit=50)
        today_ignored  = repo.get_today_ignored_signals_count()
        today_executed = repo.get_today_executed_signals_count()
        return {
            "count":          len(ignored),
            "today_ignored":  today_ignored,
            "today_executed": today_executed,
            "signals":        ignored,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail={"error": str(exc)})


@router.get("/api/news")
def api_news():
    return _repo().get_recent_news(limit=50)


@router.get("/api/source-scores")
def api_source_scores():
    return _repo().get_source_scores()


@router.get("/api/tickers/search")
def api_tickers_search(q: str = ""):
    # TODO: crypto support — extend popular_tickers.json and filter by enable_crypto setting
    if not q:
        return []
    try:
        path = Path(__file__).parent / "static/popular_tickers.json"
        tickers = json.loads(path.read_text())
        q_up = q.upper().strip()
        results = [t for t in tickers if q_up in t["symbol"].upper() or q_up in t["name"].upper()]
        return results[:8]
    except Exception:
        return []


@router.get("/api/equity-history")
def api_equity_history():
    return _repo().get_equity_history(days=30)


@router.get("/api/performance")
def api_performance():
    trades = _repo().get_all_trades()
    return PerformanceAnalytics().calculate(trades)


# ── Settings ─────────────────────────────────────────────────────────────────

@router.get("/api/settings")
def api_get_settings():
    data = UserSettingsManager().load()
    # Inject masked key representations — actual values never leave the server
    ds = data.setdefault("data_sources", {})
    for field, env_name in _KEY_FIELDS.items():
        live_key = os.environ.get(env_name, "")
        ds[field] = _mask_key(live_key)          # e.g. "••••••••1692"
        ds[f"{field}_configured"] = bool(live_key)
    return data


@router.get("/api/risk-profiles")
def api_risk_profiles():
    return RISK_PROFILES


@router.post("/api/settings")
async def api_save_settings(request: Request):
    body = await request.json()

    try:
        current     = UserSettingsManager().load()
        new_capital = body.get("initial_capital")
        old_capital = current.get("initial_capital")
        if new_capital and new_capital != old_capital:
            PaperTradingSimulator().reset_capital(float(new_capital))
    except Exception:
        pass

    # Extract and persist any new API keys to .env (masked values are ignored)
    ds = body.get("data_sources", {})
    for field, env_name in _KEY_FIELDS.items():
        value = ds.pop(field, "")          # remove from payload before saving to JSON
        if value and not set(value) <= {"•"}:
            _set_env_key(env_name, value)
        ds.pop(f"{field}_configured", None)  # never store the _configured flags

    try:
        UserSettingsManager().save(body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"ok": True}


@router.post("/api/settings/apply-profile/{profile}")
def api_apply_profile(profile: str):
    try:
        UserSettingsManager().apply_risk_profile(profile)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "profile": profile}


# ── Health check ─────────────────────────────────────────────────────────────

@router.get("/api/health")
def api_health():
    result: dict = {}

    # Claude — check key is configured (avoid paid ping)
    result["claude"] = {
        "status":     "ok" if app_settings.anthropic_api_key else "error",
        "latency_ms": 0,
    }

    # Supabase — time a lightweight query
    try:
        t0 = time.time()
        _repo()._client.table("news_analysis").select("id").limit(1).execute()
        result["supabase"] = {
            "status":     "ok",
            "latency_ms": int((time.time() - t0) * 1000),
        }
    except Exception:
        result["supabase"] = {"status": "error", "latency_ms": -1}

    # Market status
    try:
        is_open = PaperTradingSimulator().is_market_open()
        result["alpaca"] = {"status": "market_open" if is_open else "market_closed"}
    except Exception:
        result["alpaca"] = {"status": "error"}

    # Scheduler — compute next N-minute mark
    try:
        et          = datetime.now(ZoneInfo("America/New_York"))
        total_secs  = et.minute * 60 + et.second
        interval    = app_settings.cycle_interval_minutes * 60
        secs_left   = interval - (total_secs % interval)
        next_run_dt = et + timedelta(seconds=secs_left)
        result["scheduler"] = {
            "status":         "ok",
            "next_run":       next_run_dt.strftime("%H:%M:%S"),
            "seconds_until":  secs_left,
        }
    except Exception:
        result["scheduler"] = {"status": "error", "next_run": "--:--:--", "seconds_until": -1}

    return result


# ── Data Sources Health ───────────────────────────────────────────────────────

@router.get("/api/data-sources/status")
def api_data_sources_status():
    from news.sources import (
        sec_edgar, fred_api, alpha_vantage, polygon_api,
        yahoo_technical, fmp_api, tradingview, vix,
    )

    cfg    = UserSettingsManager().load()
    ds_cfg = cfg.get("data_sources", {})

    fmp_key  = os.environ.get("FMP_API_KEY", "")
    fred_key = os.environ.get("FRED_API_KEY", "")
    av_key   = os.environ.get("ALPHA_VANTAGE_KEY", "")
    poly_key = os.environ.get("POLYGON_KEY", "")

    def _check(enabled_key: str, fn):
        return fn() if ds_cfg.get(enabled_key, True) else {"status": "disabled"}

    checks = {
        # Fundamentals
        "fmp":             _check("fmp",           lambda: fmp_api.health_check(fmp_key)),
        "sec_edgar":       _check("sec_edgar",      sec_edgar.health_check),
        "fred":            _check("fred",           lambda: fred_api.health_check(fred_key)),
        # News / Sentiment
        "alpha_vantage":   _check("alpha_vantage",  lambda: alpha_vantage.health_check(av_key)),
        "polygon":         _check("polygon",        lambda: polygon_api.health_check(poly_key)),
        # Technical
        "yahoo_technical": _check("yahoo_technical", yahoo_technical.health_check),
        "tradingview":     _check("tradingview",    tradingview.health_check),
        "vix":             _check("vix",            vix.health_check),
    }

    ok_count = sum(1 for v in checks.values() if v.get("status") == "ok")
    total    = sum(1 for v in checks.values() if v.get("status") != "disabled")

    # Pull live VIX level for display
    vix_info = checks.get("vix", {})

    return {
        "enabled":    ds_cfg.get("enabled", True),
        "threshold":  ds_cfg.get("cross_validation_threshold", 0.6),
        "sources":    checks,
        "ok_count":   ok_count,
        "total":      total,
        "health":     "green" if ok_count >= 6 else "amber" if ok_count >= 3 else "red",
        "vix":        vix_info.get("vix"),
        "vix_level":  vix_info.get("level", "unknown"),
    }


# ── Live log stream (SSE) ─────────────────────────────────────────────────────

@router.get("/api/log/stream")
async def log_stream(since: int = 0):
    async def generator():
        last_seq = since
        # Flush buffered entries to new client
        for entry in get_entries(last_seq):
            yield f"data: {json.dumps(entry)}\n\n"
            last_seq = entry["seq"]
        # Poll for new entries
        while True:
            await asyncio.sleep(0.5)
            for entry in get_entries(last_seq):
                yield f"data: {json.dumps(entry)}\n\n"
                last_seq = entry["seq"]

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control":   "no-cache",
            "X-Accel-Buffering": "no",
            "Connection":      "keep-alive",
        },
    )
