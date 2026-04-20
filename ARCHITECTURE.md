# Koris Architecture

- **FastAPI** (`main.py`) — HTTP + SSE endpoints, Jinja2 dashboard templates, static file serving
- **TradingEngine** (`core/engine.py`) — orchestrates fetch → analyze → signal → order on each scheduler cycle
- **NewsAnalyzer** (`news/analyzer.py`) — Claude API (claude-sonnet-4-6) for per-article sentiment; deduplication via Supabase
- **SupabaseRepository** (`database/models.py`) — persists trades, signals, news analysis, and equity snapshots
- **PaperTradingSimulator** (`broker/alpaca_client.py`) — Alpaca paper account; no real capital at risk
