"""DaimoArc FastAPI application."""
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.middleware.sessions import SessionMiddleware

from apps.api.database import init_db, engine
from apps.api.settings_sync import sync_settings_from_env
from apps.dashboard.main import router as dashboard_router
from apps.dashboard.auth import router as auth_router
from apps.api.routers.enrichment import router as enrichment_router
from apps.api.routers.mockups import router as mockups_router
from apps.api.routers.public import router as public_router
from apps.api.routers.validation import router as validation_router
from apps.api.routers.unsubscribe import router as unsubscribe_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await init_db()
    # Sync .env settings to database
    await sync_settings_from_env()
    yield
    # Shutdown
    await engine.dispose()


app = FastAPI(
    title="DaimoArc Lead Generation",
    description="Lead generation + cold email outreach + CRM for Italian businesses",
    version="0.1.0",
    lifespan=lifespan,
)

# Session middleware for flash messages etc.
app.add_middleware(SessionMiddleware, secret_key="dev-secret-change-in-production")

# Include routers
app.include_router(dashboard_router)
app.include_router(auth_router)
app.include_router(enrichment_router)
app.include_router(mockups_router)
app.include_router(public_router)
app.include_router(validation_router)
app.include_router(unsubscribe_router)


# Root redirect to dashboard (now at /)
# The dashboard_router already handles GET / - remove this to avoid redirect loop
# @app.get("/")
# async def root():
#     return RedirectResponse(url="/")


# Health check
@app.get("/health")
async def health():
    return {"status": "ok"}


# Static files (for future use)
# app.mount("/static", StaticFiles(directory="apps/dashboard/static"), name="static")