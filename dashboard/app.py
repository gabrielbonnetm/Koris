from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from .routes import router


def create_app() -> FastAPI:
    app = FastAPI(title="InvestAI Dashboard", version="1.0.0")
    templates = Jinja2Templates(directory="dashboard/templates")
    app.include_router(router)
    return app
