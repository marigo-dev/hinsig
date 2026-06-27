from __future__ import annotations

import datetime as dt
import time
from collections.abc import Callable
from typing import Any

from app.core.config import settings
from app.services.catalog import selected_hotel_defs
from app.services.legacy_bridge import db_config, legacy_module


def _create_driver(legacy):
    if not getattr(legacy, "SELENIUM_OK", False):
        raise RuntimeError("Selenium is not installed")

    svc = legacy.ChromeService(
        legacy.ChromeDriverManager().install(),
        service_args=["--log-level=OFF"],
    )
    opts = legacy.webdriver.ChromeOptions()
    if settings.scraper_headless:
        opts.add_argument("--headless=new")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1920,1080")
    opts.add_argument("--log-level=3")
    opts.add_argument("--disable-extensions")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)

    driver = legacy.webdriver.Chrome(service=svc, options=opts)
    if not settings.scraper_headless:
        try:
            driver.minimize_window()
        except Exception:
            pass
    wait = legacy.WebDriverWait(driver, legacy.WAIT_TIMEOUT)
    return driver, wait


def _build_selected_hotel_list(tenant_id: int, target_date: dt.date) -> list[dict]:
    checkout = target_date + dt.timedelta(days=1)
    dp = f"dr-{target_date.strftime('%Y%m%d')}-{checkout.strftime('%Y%m%d')}-s"
    hotels = []
    for index, hotel in enumerate(selected_hotel_defs(tenant_id), start=1):
        trivago_id = hotel.get("id", "")
        slug = hotel.get("slug", "")
        if not trivago_id or not slug:
            continue
        url = (
            f"https://www.trivago.com.tr/tr/lm/{slug}"
            f"?search={trivago_id};{dp};drs-40;rc-1-1"
        )
        hotels.append(
            {
                "name": hotel["name"],
                "url": url,
                "id": trivago_id,
                "row": index + 1,
                "our_hotel": bool(hotel.get("our_hotel")),
            }
        )
    return hotels


def run_scrape_once(
    tenant_id: int | None = None,
    date_of_stay: dt.date | None = None,
    triggered_by: str = "api",
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> dict:
    """Run the existing Selenium scraper once and persist results.

    This intentionally reuses the proven legacy scraper. In the next phase we can
    move the browser logic into this service directly and run it from a queue.
    """
    tid = tenant_id or settings.default_tenant_id
    check_date = date_of_stay or dt.date.today()

    legacy = legacy_module("hinsig_revize")
    db = legacy_module("db")
    pipeline = legacy_module("pipeline")
    alerts = legacy_module("alerts")

    cfg = db_config()
    db.ensure_scrape_status_column(cfg)

    session_id = db.get_or_create_slot_session(cfg, tid, triggered_by=triggered_by)
    if not session_id:
        return {"ok": False, "error": "Scrape session could not be opened"}

    driver = None
    final: list[dict] = []
    try:
        driver, wait = _create_driver(legacy)
        hotels = _build_selected_hotel_list(tid, check_date)
        if progress_callback:
            progress_callback(
                {
                    "status": "running",
                    "message": "Tarayici hazir, otel fiyatlari okunuyor.",
                    "completed": 0,
                    "total": len(hotels),
                }
            )

        for index, hotel in enumerate(hotels, start=1):
            if progress_callback:
                progress_callback(
                    {
                        "status": "running",
                        "message": f"{hotel['name']} kontrol ediliyor.",
                        "current_hotel": hotel["name"],
                        "completed": index - 1,
                        "total": len(hotels),
                    }
                )
            price, status, note = legacy.scrape_price_with_retry(
                driver,
                wait,
                hotel["url"],
                expected_hotel_name=hotel["name"],
                expected_hotel_id=hotel.get("id", ""),
            )
            final.append(
                {
                    "name": hotel["name"],
                    "price": price,
                    "status": status,
                    "note": note,
                    "our_hotel": hotel.get("our_hotel", False),
                }
            )
            if progress_callback:
                progress_callback(
                    {
                        "status": "running",
                        "message": f"{hotel['name']} tamamlandi.",
                        "current_hotel": hotel["name"],
                        "completed": index,
                        "total": len(hotels),
                    }
                )
            time.sleep(2)

        if progress_callback:
            progress_callback({"message": "Sonuclar kaydediliyor."})
        saved = pipeline.process_scrape_results(cfg, session_id, final, check_date, tid)
        alert_list = alerts.detect(cfg, session_id, final, check_date, tid)
        db.save_alerts(cfg, alert_list)
        db.close_session(cfg, session_id, "success", hotels_scraped=len(final))
        return {
            "ok": True,
            "session_id": session_id,
            "date_of_stay": check_date.isoformat(),
            "results": final,
            "saved": saved,
            "alerts": alert_list,
        }
    except Exception as exc:
        db.close_session(cfg, session_id, "error", error=str(exc), error_count=1)
        return {"ok": False, "session_id": session_id, "error": str(exc), "results": final}
    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass


def run_future_scrape(
    tenant_id: int | None = None,
    days: int = 8,
    start_date: dt.date | None = None,
    end_date: dt.date | None = None,
    triggered_by: str = "api_future",
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> dict:
    tid = tenant_id or settings.default_tenant_id
    start = start_date or dt.date.today()
    if end_date and end_date > start:
        day_count = min((end_date - start).days, 30)
    else:
        day_count = max(1, min(int(days or 1), 30))
    dates = [start + dt.timedelta(days=i) for i in range(day_count)]

    legacy = legacy_module("hinsig_revize")
    db = legacy_module("db")
    pipeline = legacy_module("pipeline")
    alerts = legacy_module("alerts")

    cfg = db_config()
    db.ensure_scrape_status_column(cfg)

    session_id = db.get_or_create_slot_session(cfg, tid, triggered_by=triggered_by)
    if not session_id:
        return {"ok": False, "error": "Scrape session could not be opened"}

    driver = None
    all_results: list[dict] = []
    saved_total = {"saved": 0, "skipped": 0, "errors": 0}
    alert_list: list[dict] = []

    try:
        driver, wait = _create_driver(legacy)
        total_steps = 0
        hotels_by_date: dict[dt.date, list[dict]] = {}
        for check_date in dates:
            hotels = _build_selected_hotel_list(tid, check_date)
            hotels_by_date[check_date] = hotels
            total_steps += len(hotels)

        completed = 0
        if progress_callback:
            progress_callback(
                {
                    "status": "running",
                    "message": f"{day_count} gunluk gelecek fiyat cekimi basladi.",
                    "completed": 0,
                    "total": total_steps,
                }
            )

        for check_date in dates:
            final_for_date: list[dict] = []
            hotels = hotels_by_date[check_date]
            for hotel in hotels:
                if progress_callback:
                    progress_callback(
                        {
                            "status": "running",
                            "message": f"{check_date.isoformat()} - {hotel['name']} kontrol ediliyor.",
                            "current_hotel": hotel["name"],
                            "completed": completed,
                            "total": total_steps,
                        }
                    )
                price, status, note = legacy.scrape_price_with_retry(
                    driver,
                    wait,
                    hotel["url"],
                    expected_hotel_name=hotel["name"],
                    expected_hotel_id=hotel.get("id", ""),
                )
                row = {
                    "name": hotel["name"],
                    "price": price,
                    "status": status,
                    "note": note,
                    "our_hotel": hotel.get("our_hotel", False),
                    "date_of_stay": check_date.isoformat(),
                }
                final_for_date.append(row)
                all_results.append(row)
                completed += 1
                if progress_callback:
                    progress_callback(
                        {
                            "status": "running",
                            "message": f"{check_date.isoformat()} - {hotel['name']} tamamlandi.",
                            "current_hotel": hotel["name"],
                            "completed": completed,
                            "total": total_steps,
                        }
                    )
                time.sleep(2)

            if progress_callback:
                progress_callback({"message": f"{check_date.isoformat()} sonuclari kaydediliyor."})
            saved = pipeline.process_scrape_results(cfg, session_id, final_for_date, check_date, tid)
            for key in saved_total:
                saved_total[key] += int(saved.get(key, 0)) if isinstance(saved, dict) else 0
            date_alerts = alerts.detect(cfg, session_id, final_for_date, check_date, tid)
            alert_list.extend(date_alerts)

        db.save_alerts(cfg, alert_list)
        db.close_session(cfg, session_id, "success", hotels_scraped=len(all_results))
        return {
            "ok": True,
            "session_id": session_id,
            "days": day_count,
            "date_from": dates[0].isoformat(),
            "date_to": dates[-1].isoformat(),
            "results": all_results,
            "saved": saved_total,
            "alerts": alert_list,
        }
    except Exception as exc:
        db.close_session(cfg, session_id, "error", error=str(exc), error_count=1)
        return {"ok": False, "session_id": session_id, "error": str(exc), "results": all_results}
    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass
