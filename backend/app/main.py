from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.admin import router as admin_router
from app.api.routes.ai import router as ai_router
from app.api.routes.analysis import router as analysis_router
from app.api.routes.auth import router as auth_router
from app.api.routes.dashboard import router as dashboard_router
from app.api.routes.health import router as health_router
from app.api.routes.hotels import router as hotels_router
from app.api.routes.imports import router as imports_router
from app.api.routes.occupancy import router as occupancy_router
from app.api.routes.prices import router as prices_router
from app.api.routes.reports import router as reports_router
from app.api.routes.settings import router as settings_router
from app.api.routes.setup import router as setup_router
from app.api.routes.tenants import router as tenants_router
from app.api.routes.users import router as users_router
from app.core.config import settings
from app.services.saas import ensure_saas_schema


app = FastAPI(title=settings.app_name, version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(tenants_router)
app.include_router(users_router)
app.include_router(setup_router)
app.include_router(dashboard_router)
app.include_router(prices_router)
app.include_router(hotels_router)
app.include_router(occupancy_router)
app.include_router(imports_router)
app.include_router(settings_router)
app.include_router(analysis_router)
app.include_router(ai_router)
app.include_router(reports_router)
app.include_router(admin_router)


@app.on_event("startup")
def startup() -> None:
    ensure_saas_schema()


@app.get("/")
def root() -> dict:
    return {
        "name": settings.app_name,
        "version": "0.1.0",
        "docs": "/docs",
    }
