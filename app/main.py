"""FastAPI application."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api.routes import admin, agent, approvals, auth, chat, health, orders, tickets
from app.config import get_settings
from app.errors import ConfigurationError


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Northstar Goods Support API",
        version=__version__,
        summary="Multi-agent customer support with policy retrieval and approved actions.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(chat.router)
    app.include_router(orders.router)
    app.include_router(approvals.router)
    app.include_router(tickets.router)
    app.include_router(agent.router)
    app.include_router(admin.router)

    @app.get("/")
    def root() -> dict:
        return {
            "name": settings.app_name,
            "version": __version__,
            "health": "/health",
            "docs": "/docs",
        }

    @app.exception_handler(ConfigurationError)
    def configuration_error(_request, exc: ConfigurationError):
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    return app


app = create_app()
