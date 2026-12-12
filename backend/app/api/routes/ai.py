from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends

from app.api.deps import auth_context
from app.services.ai_history import (
    ai_recommendation_history,
    create_ai_recommendation,
    latest_ai_recommendation,
    update_feedback,
)
from app.services.ai_pricing import ai_price_advice, explain_price_question

router = APIRouter(prefix="/ai", tags=["ai"])


class FeedbackPayload(BaseModel):
    status: str
    note: str | None = None


class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)


class ExplainPayload(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    date_of_stay: dt.date | None = None
    language: str = "en"
    history: list[ChatHistoryItem] = Field(default_factory=list)


@router.get("/price-advice")
def get_ai_price_advice(
    date_of_stay: dt.date | None = None,
    language: str = "en",
    ctx: dict = Depends(auth_context),
) -> dict:
    return ai_price_advice(int(ctx["tenant_id"]), date_of_stay, language)


@router.post("/explain")
def explain_recommendation(payload: ExplainPayload, ctx: dict = Depends(auth_context)) -> dict:
    return explain_price_question(
        int(ctx["tenant_id"]),
        payload.question,
        payload.date_of_stay,
        payload.language,
        [item.model_dump() for item in payload.history],
    )


@router.post("/recommendations")
def create_recommendation(date_of_stay: dt.date | None = None, ctx: dict = Depends(auth_context)) -> dict:
    return create_ai_recommendation(int(ctx["tenant_id"]), date_of_stay, int(ctx["id"]))


@router.get("/recommendations/latest")
def latest_recommendation(ctx: dict = Depends(auth_context)) -> dict:
    return latest_ai_recommendation(int(ctx["tenant_id"]))


@router.get("/recommendations/history")
def recommendation_history(limit: int = 30, ctx: dict = Depends(auth_context)) -> dict:
    return ai_recommendation_history(int(ctx["tenant_id"]), limit)


@router.patch("/recommendations/{recommendation_id}/feedback")
def recommendation_feedback(
    recommendation_id: int,
    payload: FeedbackPayload,
    ctx: dict = Depends(auth_context),
) -> dict:
    return update_feedback(int(ctx["tenant_id"]), recommendation_id, payload.status, payload.note)
