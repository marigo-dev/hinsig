from __future__ import annotations

import datetime as dt
import json
import re
import time
import unicodedata
from typing import Any

import requests

from app.core.config import settings
from app.services.ai_tools import pricing_context


def _system_prompt(language: str) -> str:
    response_language = "English" if language == "en" else "Turkish"
    return f"""You are Hinsig AI, a hotel revenue management assistant.
Use only the supplied tool data. Currency is TRY.
Produce a daily pricing action that balances revenue and occupancy.
Use quality_adjusted market values for pricing decisions. Raw market values are descriptive only.
Hotel quality scores represent relative brand, location, facilities and guest preference strength.
State uncertainty clearly and respond in concise, operational {response_language}.
Never describe target occupancy as actual occupancy when PMS occupancy is missing.

Return only this JSON object:
{{
  "recommended_price": number | null,
  "action": "increase" | "decrease" | "hold" | "wait_for_data",
  "confidence": number,
  "title": string,
  "summary": string,
  "reasons": string[],
  "risks": string[],
  "next_steps": string[]
}}
"""

_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 300
_MONTHS = {
    "ocak": 1,
    "january": 1,
    "şubat": 2,
    "subat": 2,
    "february": 2,
    "mart": 3,
    "march": 3,
    "nisan": 4,
    "april": 4,
    "mayıs": 5,
    "mayis": 5,
    "may": 5,
    "haziran": 6,
    "june": 6,
    "temmuz": 7,
    "july": 7,
    "ağustos": 8,
    "agustos": 8,
    "august": 8,
    "eylül": 9,
    "eylul": 9,
    "september": 9,
    "ekim": 10,
    "october": 10,
    "kasım": 11,
    "kasim": 11,
    "november": 11,
    "aralık": 12,
    "aralik": 12,
    "december": 12,
}


def ai_price_advice(
    tenant_id: int | None = None,
    date_of_stay: dt.date | None = None,
    language: str = "tr",
) -> dict[str, Any]:
    tid = tenant_id or settings.default_tenant_id
    stay_date = date_of_stay or dt.date.today()
    language = "en" if language.lower().startswith("en") else "tr"
    cache_key = f"{tid}:{stay_date.isoformat()}:{settings.ollama_model}:{language}"
    cached = _CACHE.get(cache_key)
    if cached and time.time() - cached[0] < _CACHE_TTL_SECONDS:
        return {**cached[1], "cached": True}

    context = pricing_context(tid, stay_date)
    if not context.get("ok"):
        return {"ok": False, "source": "tool_context", **context}

    payload = {
        "model": settings.ollama_model,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.2, "num_ctx": 8192},
        "messages": [
            {"role": "system", "content": _system_prompt(language)},
            {
                "role": "user",
                "content": (
                    "Create a price recommendation for the requested stay date from this tool data.\n"
                    f"{json.dumps(context, ensure_ascii=False, default=str)}"
                ),
            },
        ],
    }

    try:
        response = requests.post(
            f"{settings.ollama_base_url.rstrip('/')}/api/chat",
            json=payload,
            timeout=90,
        )
        response.raise_for_status()
        raw = response.json().get("message", {}).get("content", "")
        advice = _parse_json(raw)
        result = {
            "ok": True,
            "source": "ollama",
            "model": settings.ollama_model,
            "advice": _normalize_advice(advice, context, language),
            "context": context,
        }
        _CACHE[cache_key] = (time.time(), result)
        return result
    except Exception as exc:
        fallback = context["tool_results"].get("rule_recommendation")
        result = {
            "ok": False,
            "source": "fallback",
            "model": settings.ollama_model,
            "error": str(exc),
            "advice": _fallback_advice(fallback, context, language),
            "context": context,
        }
        _CACHE[cache_key] = (time.time(), result)
        return result


def cached_or_fast_price_advice(
    tenant_id: int | None = None,
    date_of_stay: dt.date | None = None,
    language: str = "tr",
) -> dict[str, Any]:
    tid = tenant_id or settings.default_tenant_id
    stay_date = date_of_stay or dt.date.today()
    language = "en" if language.lower().startswith("en") else "tr"
    cache_key = f"{tid}:{stay_date.isoformat()}:{settings.ollama_model}:{language}"
    cached = _CACHE.get(cache_key)
    if cached and time.time() - cached[0] < _CACHE_TTL_SECONDS:
        return {**cached[1], "cached": True}

    context = pricing_context(tid, stay_date)
    if not context.get("ok"):
        return {"ok": False, "source": "tool_context", **context}
    rule = context["tool_results"].get("rule_recommendation")
    return {
        "ok": True,
        "source": "fast_fallback",
        "model": settings.ollama_model,
        "advice": _fallback_advice(rule, context, language),
        "context": context,
    }


def explain_price_question(
    tenant_id: int,
    question: str,
    date_of_stay: dt.date | None = None,
    language: str = "tr",
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    language = "en" if language.lower().startswith("en") else "tr"
    clean_history = _clean_history(history)
    resolved_date = _resolve_conversation_date(question, clean_history, date_of_stay)
    context = pricing_context(tenant_id, resolved_date)
    tool_results = context.get("tool_results") or {}
    pricing = tool_results.get("rule_recommendation") or {}
    date_facts = _date_facts(context)
    payload = {
        "model": settings.ollama_model,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.15, "num_ctx": 8192},
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are Hinsig AI, a hotel revenue assistant. Answer in the requested language. "
                    "Use only date_facts and pricing_context. Numeric facts in date_facts are authoritative. "
                    "Never assign own_hotel_price to a competitor. Match hotel names to hotel_prices exactly. "
                    "If the date changes, discard prices and recommendations from earlier dates. "
                    "Use conversation_history only to resolve phrases such as 'that day', 'that hotel' or 'its price'. "
                    "Do not mention an internal model, rule engine or tool. State missing data clearly. "
                    "Answer the direct question first, then explain briefly. "
                    'Sadece {"answer": string, "used_signals": string[]} JSON nesnesi dondur.'
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "question": question.strip(),
                        "requested_language": language,
                        "resolved_date": resolved_date.isoformat(),
                        "conversation_history": clean_history,
                        "date_facts": date_facts,
                        "current_recommendation": {
                            "recommended_price": pricing.get("recommended_price"),
                            "confidence": min(float(pricing.get("confidence") or 0.5), 0.65)
                            if not date_facts["actual_occupancy_available"]
                            else pricing.get("confidence"),
                            "factors": pricing.get("factors") or [],
                            "warnings": pricing.get("warnings") or [],
                        },
                        "pricing_context": context,
                    },
                    ensure_ascii=False,
                    default=str,
                ),
            },
        ],
    }
    try:
        response = requests.post(
            f"{settings.ollama_base_url.rstrip('/')}/api/chat",
            json=payload,
            timeout=90,
        )
        response.raise_for_status()
        parsed = _parse_json(response.json().get("message", {}).get("content", ""))
        answer = str(parsed.get("answer") or "").strip()
        if not answer:
            raise ValueError("Empty explanation")
        used_signals = _list_of_strings(parsed.get("used_signals"))
        occupancy = tool_results.get("occupancy_snapshot") or {}
        if occupancy.get("occupancy_pct") is None:
            prefix = (
                "PMS occupancy and ADR are unavailable; this assessment uses target occupancy "
                if language == "en"
                else "PMS doluluk ve ADR verisi bulunmuyor; değerlendirme gerçek doluluğa değil hedef doluluk "
            )
            suffix = "as an assumption. " if language == "en" else "varsayımına dayanıyor. "
            answer = f"{prefix}{suffix}{answer}"
            used_signals = [
                signal
                for signal in used_signals
                if "doluluk" not in signal.casefold() and "occupancy" not in signal.casefold()
            ]
        referenced_prices = _currency_values(question)
        recommended_price = date_facts.get("recommended_price")
        mismatched_prices = [
            price
            for price in referenced_prices
            if recommended_price is not None and abs(price - float(recommended_price)) >= 1
        ]
        asks_why = "neden" in question.casefold() or "why" in question.casefold()
        if asks_why and mismatched_prices:
            stale_price = mismatched_prices[-1]
            referenced_hotel = _find_referenced_hotel(
                question,
                clean_history,
                date_facts.get("hotel_prices") or [],
            )
            answer = _mismatched_price_answer(
                language=language,
                resolved_date=resolved_date,
                stale_price=stale_price,
                date_facts=date_facts,
                referenced_hotel=referenced_hotel,
            )
        return {
            "ok": True,
            "answer": answer,
            "used_signals": used_signals,
            "resolved_date": resolved_date.isoformat(),
        }
    except Exception:
        reasons = pricing.get("factors") or []
        reasons = [item[0] if isinstance(item, (list, tuple)) and item else item for item in reasons]
        fallback = " ".join(str(reason) for reason in reasons[:3]).strip()
        return {
            "ok": bool(fallback),
            "answer": fallback or (
                "There is not enough current data to explain this price."
                if language == "en"
                else "Bu fiyatı açıklamak için yeterli güncel veri bulunmuyor."
            ),
            "used_signals": [],
            "resolved_date": resolved_date.isoformat(),
        }


def _clean_history(history: list[dict[str, str]] | None) -> list[dict[str, str]]:
    cleaned = []
    for item in (history or [])[-12:]:
        role = str(item.get("role") or "")
        content = str(item.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            cleaned.append({"role": role, "content": content[:1000]})
    return cleaned


def _resolve_conversation_date(
    question: str,
    history: list[dict[str, str]],
    fallback: dt.date | None,
) -> dt.date:
    candidates = [question]
    candidates.extend(
        item["content"]
        for item in reversed(history)
        if item.get("role") == "user"
    )
    for text in candidates:
        parsed = _parse_date_from_text(text)
        if parsed:
            return parsed
    return fallback or dt.date.today()


def _parse_date_from_text(text: str) -> dt.date | None:
    normalized = text.casefold()
    for pattern in (
        r"\b(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b",
        r"\b(\d{1,2})[-/.](\d{1,2})[-/.](20\d{2})\b",
    ):
        match = re.search(pattern, normalized)
        if not match:
            continue
        first, second, third = (int(value) for value in match.groups())
        try:
            return dt.date(first, second, third) if first >= 2000 else dt.date(third, second, first)
        except ValueError:
            continue

    month_names = "|".join(re.escape(name) for name in sorted(_MONTHS, key=len, reverse=True))
    match = re.search(rf"\b(\d{{1,2}})\s+({month_names})(?:\s+(20\d{{2}}))?\b", normalized)
    if match:
        day = int(match.group(1))
        month = _MONTHS[match.group(2)]
        year = int(match.group(3) or dt.date.today().year)
        try:
            return dt.date(year, month, day)
        except ValueError:
            return None
    return None


def _date_facts(context: dict[str, Any]) -> dict[str, Any]:
    tool_results = context.get("tool_results") or {}
    settings_data = tool_results.get("hotel_settings") or {}
    market = tool_results.get("market_snapshot") or {}
    occupancy = tool_results.get("occupancy_snapshot") or {}
    pricing = tool_results.get("rule_recommendation") or {}
    hotel_prices = [
        {
            "hotel_name": row.get("hotel_name"),
            "is_own_hotel": bool(row.get("is_own")),
            "price": row.get("price"),
            "availability": row.get("availability"),
        }
        for row in (tool_results.get("compset_today") or [])
    ]
    priced_hotels = [row for row in hotel_prices if row.get("price") is not None]
    highest = max(priced_hotels, key=lambda row: float(row["price"])) if priced_hotels else None
    return {
        "stay_date": context.get("date_of_stay"),
        "own_hotel_name": settings_data.get("own_hotel_name"),
        "own_hotel_price": market.get("own_price"),
        "market_average": market.get("market_avg"),
        "quality_adjusted_market_average": market.get("quality_adjusted_avg"),
        "quality_adjusted_market_benchmark": market.get("quality_adjusted_benchmark"),
        "own_quality_score": market.get("own_quality_score"),
        "market_minimum": market.get("market_min"),
        "market_maximum": market.get("market_max"),
        "recommended_price": pricing.get("recommended_price"),
        "actual_occupancy": occupancy.get("occupancy_pct"),
        "actual_adr": occupancy.get("adr"),
        "actual_occupancy_available": occupancy.get("occupancy_pct") is not None,
        "highest_priced_hotel": highest,
        "hotel_prices": hotel_prices,
    }


def _currency_values(text: str) -> list[float]:
    values = []
    for match in re.finditer(r"\b(\d[\d.,]*)\s*(?:tl|try)\b", text.casefold()):
        raw = match.group(1)
        if "," in raw and "." in raw:
            raw = raw.replace(".", "").replace(",", ".")
        elif raw.count(".") == 1 and len(raw.rsplit(".", 1)[1]) == 3:
            raw = raw.replace(".", "")
        elif raw.count(",") == 1 and len(raw.rsplit(",", 1)[1]) == 3:
            raw = raw.replace(",", "")
        else:
            raw = raw.replace(",", ".")
        try:
            values.append(float(raw))
        except ValueError:
            continue
    return values


def _format_price(value: Any, language: str) -> str:
    formatted = f"{float(value):,.0f}"
    return formatted.replace(",", ".") if language == "tr" else formatted


def _normalize_search_text(value: str) -> str:
    translated = value.casefold().translate(
        str.maketrans({"ı": "i", "ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c"})
    )
    decomposed = unicodedata.normalize("NFKD", translated)
    ascii_text = "".join(character for character in decomposed if not unicodedata.combining(character))
    return " ".join(re.sub(r"[^a-z0-9?]+", " ", ascii_text).split())


def _find_referenced_hotel(
    question: str,
    history: list[dict[str, str]],
    hotel_prices: list[dict[str, Any]],
) -> dict[str, Any] | None:
    texts = [question]
    texts.extend(item["content"] for item in reversed(history))
    hotels = sorted(
        (row for row in hotel_prices if row.get("hotel_name")),
        key=lambda row: len(str(row["hotel_name"])),
        reverse=True,
    )
    for text in texts:
        normalized_text = _normalize_search_text(text)
        for hotel in hotels:
            normalized_name = _normalize_search_text(str(hotel["hotel_name"]))
            stable_prefix = " ".join(normalized_name.split()[:2])
            if normalized_name in normalized_text or (
                len(stable_prefix) >= 6 and stable_prefix in normalized_text
            ):
                return hotel
    return None


def _mismatched_price_answer(
    *,
    language: str,
    resolved_date: dt.date,
    stale_price: float,
    date_facts: dict[str, Any],
    referenced_hotel: dict[str, Any] | None,
) -> str:
    recommended = date_facts.get("recommended_price")
    own_name = date_facts.get("own_hotel_name") or "Own hotel"
    own_price = date_facts.get("own_hotel_price")
    market_average = date_facts.get("market_average")
    gap_pct = None
    if own_price is not None and market_average:
        gap_pct = round((float(market_average) - float(own_price)) / float(market_average) * 100)
    hotel_sentence = ""
    if referenced_hotel and referenced_hotel.get("price") is not None:
        if language == "en":
            hotel_sentence = (
                f"{referenced_hotel['hotel_name']} is {_format_price(referenced_hotel['price'], language)} TL, "
            )
        else:
            hotel_sentence = (
                f"{referenced_hotel['hotel_name']} fiyatı "
                f"{_format_price(referenced_hotel['price'], language)} TL, "
            )

    if language == "en":
        reason = (
            f"The recommendation reflects {own_name} at {_format_price(own_price, language)} TL, "
            f"about {gap_pct}% below the market average"
            if gap_pct is not None
            else "The recommendation reflects the available market position"
        )
        occupancy_note = (
            " Actual PMS occupancy and ADR are unavailable, so confidence is limited."
            if not date_facts.get("actual_occupancy_available")
            else ""
        )
        return (
            f"On {resolved_date.isoformat()}, {hotel_sentence}the market average is "
            f"{_format_price(market_average, language)} TL and the current Hinsig AI recommendation is "
            f"{_format_price(recommended, language)} TL. {_format_price(stale_price, language)} TL is not "
            f"the verified recommendation for this date. {reason}.{occupancy_note}"
        )

    reason = (
        f"Öneri, {own_name} fiyatının {_format_price(own_price, language)} TL ile piyasa "
        f"ortalamasının yaklaşık %{gap_pct} altında olmasına dayanıyor"
        if gap_pct is not None
        else "Öneri mevcut piyasa konumuna dayanıyor"
    )
    occupancy_note = (
        " PMS doluluk ve ADR verisi olmadığı için güven seviyesi sınırlıdır."
        if not date_facts.get("actual_occupancy_available")
        else ""
    )
    return (
        f"{resolved_date.strftime('%d.%m.%Y')} tarihinde {hotel_sentence}piyasa ortalaması "
        f"{_format_price(market_average, language)} TL, güncel Hinsig AI önerisi "
        f"{_format_price(recommended, language)} TL'dir. {_format_price(stale_price, language)} TL "
        f"bu tarihin doğrulanmış önerisi değildir. {reason}.{occupancy_note}"
    )


def _parse_json(raw: str) -> dict[str, Any]:
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


def _normalize_advice(advice: dict[str, Any], context: dict[str, Any], language: str) -> dict[str, Any]:
    rule = context["tool_results"].get("rule_recommendation") or {}
    recommended = advice.get("recommended_price") or rule.get("recommended_price")
    action = advice.get("action") or "hold"
    if action not in {"increase", "decrease", "hold", "wait_for_data"}:
        action = "hold"
    confidence = advice.get("confidence", rule.get("confidence", 0.5))
    try:
        confidence = max(0, min(1, float(confidence)))
    except Exception:
        confidence = 0.5
    occupancy = context["tool_results"].get("occupancy_snapshot") or {}
    market = context["tool_results"].get("market_snapshot") or {}
    low_occupancy_guard = False
    try:
        stay_date = dt.date.fromisoformat(str(context.get("date_of_stay")))
        days_to_stay = max(0, (stay_date - dt.date.today()).days)
        actual_occupancy = occupancy.get("occupancy_pct")
        rule_price = rule.get("recommended_price")
        if actual_occupancy is not None and float(actual_occupancy) < 55 and days_to_stay <= 3 and rule_price:
            recommended = min(float(recommended), float(rule_price))
            low_occupancy_guard = True
    except (TypeError, ValueError):
        pass
    settings_data = context["tool_results"].get("hotel_settings") or {}
    configured_floor = float(settings_data.get("base_price") or 0)
    rule_price = rule.get("recommended_price")
    if rule_price and recommended:
        lower_bound = max(configured_floor, float(rule_price) * 0.95)
        recommended = max(lower_bound, min(float(rule_price) * 1.05, float(recommended)))
    reasons = [
        reason
        for reason in _list_of_strings(advice.get("reasons"))
        if "rule" not in reason.casefold() and "kural" not in reason.casefold()
    ]
    risks = _list_of_strings(advice.get("risks"))
    next_steps = _list_of_strings(advice.get("next_steps"))
    summary = str(advice.get("summary") or ("Data reviewed." if language == "en" else "Veriler incelendi."))
    title = str(advice.get("title") or ("AI price recommendation" if language == "en" else "AI fiyat tavsiyesi"))
    current_price = market.get("own_price")
    if current_price and recommended:
        if float(recommended) > float(current_price) * 1.02:
            action = "increase"
        elif float(recommended) < float(current_price) * 0.98:
            action = "decrease"
        else:
            action = "hold"
    if low_occupancy_guard:
        if language == "en":
            if action == "increase":
                title = "Raise the rate to the configured floor"
                summary = (
                    f"Occupancy is {float(occupancy['occupancy_pct']):.0f}%, but the current rate is below "
                    f"the {configured_floor:,.0f} TL floor. The increase is limited to the floor."
                )
            else:
                title = "Reduce price while occupancy is low" if action == "decrease" else "Hold price while occupancy is low"
                summary = (
                    f"Occupancy is {float(occupancy['occupancy_pct']):.0f}%. "
                    "The low last-minute occupancy guard prevents a price increase"
                    + (" and supports a controlled reduction." if action == "decrease" else ".")
                )
            reasons = ["Actual occupancy is below 55% close to the stay date.", *reasons][:6]
            risks = ["Increasing the rate now may slow last-minute conversion.", *risks][:6]
        else:
            if action == "increase":
                title = "Fiyati tanimli taban seviyeye yukseltin"
                summary = (
                    f"Doluluk %{float(occupancy['occupancy_pct']):.0f}, ancak mevcut fiyat "
                    f"{configured_floor:,.0f} TL tabanin altinda. Artis taban fiyatla sinirli."
                )
            else:
                title = "Doluluk dusukken fiyati dusurun" if action == "decrease" else "Doluluk dusukken fiyati koruyun"
                summary = (
                    f"Doluluk %{float(occupancy['occupancy_pct']):.0f}. "
                    "Dusuk son dakika dolulugu korumasi fiyat artisini engelliyor"
                    + (" ve kontrollu bir indirimi destekliyor." if action == "decrease" else ".")
                )
            reasons = ["Konaklama tarihi yakinken gercek doluluk %55'in altinda.", *reasons][:6]
            risks = ["Simdi fiyat artirmak son dakika donusumunu yavaslatabilir.", *risks][:6]
    elif language == "en":
        title = {
            "increase": "Increase price",
            "decrease": "Decrease price",
            "hold": "Hold price",
            "wait_for_data": "Wait for more data",
        }[action]
    else:
        title = {
            "increase": "Fiyati artirin",
            "decrease": "Fiyati dusurun",
            "hold": "Fiyati koruyun",
            "wait_for_data": "Daha fazla veri bekleyin",
        }[action]
    if occupancy.get("occupancy_pct") is None:
        confidence = min(confidence, 0.65)
        reasons = [
            reason
            for reason in reasons
            if "doluluk" not in reason.casefold() and "occupancy" not in reason.casefold()
        ]
        next_steps = [
            step
            for step in next_steps
            if "doluluk" not in step.casefold() and "occupancy" not in step.casefold()
        ]
        if language == "en":
            summary = (
                "PMS occupancy and ADR are unavailable. The recommendation uses competitor prices, "
                "market position, day of week and target occupancy as an assumption."
            )
            risks = ["Confidence is limited without actual occupancy and ADR.", *risks][:6]
        else:
            summary = (
                "PMS doluluk ve ADR verisi bulunmuyor. Öneri; rakip fiyatları, piyasa konumu, "
                "haftanın günü ve hedef doluluk varsayımıyla oluşturuldu."
            )
            risks = ["Gerçek doluluk ve ADR olmadan fiyat tavsiyesinin güveni sınırlıdır.", *risks][:6]
    return {
        "recommended_price": int(recommended) if recommended else None,
        "action": action,
        "confidence": confidence,
        "title": title,
        "summary": summary,
        "reasons": reasons,
        "risks": risks,
        "next_steps": next_steps,
    }


def _fallback_advice(rule: dict | None, context: dict[str, Any], language: str) -> dict[str, Any]:
    if not rule:
        if language == "en":
            return {
                "recommended_price": None,
                "action": "wait_for_data",
                "confidence": 0.2,
                "title": "Waiting for pricing data",
                "summary": "Hinsig AI could not find enough current data for a recommendation.",
                "reasons": [],
                "risks": ["Price or occupancy data may be missing."],
                "next_steps": ["Update prices.", "Upload the occupancy report."],
            }
        return {
            "recommended_price": None,
            "action": "wait_for_data",
            "confidence": 0.2,
            "title": "Hinsig AI icin veri bekleniyor",
            "summary": "Hinsig AI yanit vermedi ve kural motoru da yeterli fiyat verisi bulamadi.",
            "reasons": [],
            "risks": ["Fiyat veya doluluk verisi eksik olabilir."],
            "next_steps": ["Fiyatlari cekin.", "Doluluk PDF'ini yukleyin."],
        }
    current = rule.get("current_price")
    recommended = rule.get("recommended_price")
    action = "hold"
    if current and recommended and recommended > current * 1.02:
        action = "increase"
    elif current and recommended and recommended < current * 0.98:
        action = "decrease"
    if language == "en":
        return {
            "recommended_price": recommended,
            "action": action,
            "confidence": min(float(rule.get("confidence", 0.5)), 0.65),
            "title": "Hinsig AI recommendation",
            "summary": "The recommendation uses the available market and hotel inputs.",
            "reasons": ["Current market position and pricing inputs were evaluated."],
            "risks": ["Review actual occupancy before publishing the price."],
            "next_steps": ["Compare the recommendation with current pickup and market prices."],
        }
    return {
        "recommended_price": recommended,
        "action": action,
        "confidence": min(float(rule.get("confidence", 0.5)), 0.65),
        "title": "Hinsig AI güvenli fiyat tavsiyesi",
        "summary": "Hinsig AI mevcut otel, doluluk ve piyasa verilerinden güvenli bir fiyat tavsiyesi oluşturdu.",
        "reasons": [factor[0] for factor in rule.get("factors", [])[:4]],
        "risks": rule.get("warnings", [])[:3],
        "next_steps": ["Doluluk ve pickup verisini kontrol edin.", "Tavsiyeyi güncel rakip fiyatlarıyla karşılaştırın."],
    }


def _list_of_strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()][:6]
