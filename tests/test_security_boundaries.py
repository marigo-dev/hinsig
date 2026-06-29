from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi import HTTPException


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
for path in (str(ROOT), str(BACKEND)):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.api import deps
from app.api.routes import analysis as analysis_route
from app.api.routes import ai as ai_route
from app.api.routes import settings as settings_route
from app.api.routes import setup as setup_route


def test_missing_or_invalid_auth_context_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deps, "current_user", lambda token: None)

    with pytest.raises(HTTPException) as exc:
        deps.auth_context(None)
    assert exc.value.status_code == 401

    with pytest.raises(HTTPException) as exc:
        deps.auth_context("Bearer invalid-token")
    assert exc.value.status_code == 401


def test_role_guard_rejects_analyst_mutation() -> None:
    guard = deps.require_role("owner", "manager")

    with pytest.raises(HTTPException) as exc:
        guard(ctx={"role": "analyst", "tenant_id": 1})
    assert exc.value.status_code == 403

    assert guard(ctx={"role": "manager", "tenant_id": 1})["role"] == "manager"


def test_analysis_uses_authenticated_tenant(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, int] = {}

    def fake_summary(tenant_id: int, days: int) -> dict:
        captured.update(tenant_id=tenant_id, days=days)
        return {"ok": True}

    monkeypatch.setattr(analysis_route, "analysis_summary", fake_summary)
    assert analysis_route.get_analysis(days=14, ctx={"tenant_id": 27}) == {"ok": True}
    assert captured == {"tenant_id": 27, "days": 14}


def test_settings_uses_authenticated_tenant(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        settings_route,
        "get_app_settings",
        lambda tenant_id: {"tenant_id": tenant_id},
    )
    assert settings_route.read_settings(ctx={"tenant_id": 9}) == {"tenant_id": 9}


def test_ai_advice_uses_authenticated_tenant(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        ai_route,
        "ai_price_advice",
        lambda tenant_id, date_of_stay, language: {
            "tenant_id": tenant_id,
            "language": language,
        },
    )
    result = ai_route.get_ai_price_advice(language="en", ctx={"tenant_id": 12})
    assert result == {"tenant_id": 12, "language": "en"}


def test_hotel_delete_requires_admin_key_and_uses_authenticated_tenant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(HTTPException) as exc:
        setup_route.remove_hotel(
            42,
            x_admin_key="wrong",
            ctx={"role": "admin", "tenant_id": 5},
        )
    assert exc.value.status_code == 403

    monkeypatch.setattr(
        setup_route,
        "delete_hotel",
        lambda hotel_id, tenant_id: {
            "ok": True,
            "hotel_id": hotel_id,
            "tenant_id": tenant_id,
        },
    )
    result = setup_route.remove_hotel(
        42,
        x_admin_key=setup_route.settings.admin_key,
        ctx={"role": "admin", "tenant_id": 5},
    )
    assert result == {"ok": True, "hotel_id": 42, "tenant_id": 5}
