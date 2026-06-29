from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import secrets
from typing import Any

from app.core.config import settings
from app.services.legacy_bridge import db_config, legacy_module


DEFAULT_ADMIN_EMAIL = "admin@hinsig.local"
DEFAULT_ADMIN_PASSWORD = "hinsig-admin"
ROLES = ("owner", "manager", "analyst", "admin")


def ensure_saas_schema() -> None:
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS roles (
            name TEXT PRIMARY KEY,
            description TEXT
        );

        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL DEFAULT '',
            password_hash TEXT NOT NULL,
            active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS tenant_users (
            tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL REFERENCES roles(name),
            active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (tenant_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS auth_sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            expires_at TIMESTAMPTZ NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS data_imports (
            id SERIAL PRIMARY KEY,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            filename TEXT NOT NULL,
            parser TEXT NOT NULL DEFAULT 'unknown',
            source_format TEXT NOT NULL DEFAULT 'unknown',
            status TEXT NOT NULL DEFAULT 'needs_review',
            parsed_count INTEGER NOT NULL DEFAULT 0,
            saved_count INTEGER NOT NULL DEFAULT 0,
            error_count INTEGER NOT NULL DEFAULT 0,
            warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
            uploaded_by INTEGER REFERENCES users(id),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            confirmed_at TIMESTAMPTZ
        );

        CREATE TABLE IF NOT EXISTS import_rows (
            id SERIAL PRIMARY KEY,
            import_id INTEGER NOT NULL REFERENCES data_imports(id) ON DELETE CASCADE,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            check_date DATE NOT NULL,
            otb_rooms INTEGER,
            total_rooms INTEGER,
            occ_pct NUMERIC(5,2),
            adr NUMERIC(12,2),
            otb_revenue NUMERIC(14,2),
            source TEXT NOT NULL DEFAULT 'pms_import',
            confidence NUMERIC(4,3) NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'ready',
            error TEXT,
            raw JSONB NOT NULL DEFAULT '{}'::jsonb
        );

        CREATE TABLE IF NOT EXISTS ai_recommendations (
            id SERIAL PRIMARY KEY,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            date_of_stay DATE NOT NULL,
            recommended_price NUMERIC(12,2),
            action TEXT NOT NULL,
            confidence NUMERIC(4,3) NOT NULL DEFAULT 0,
            title TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
            risks JSONB NOT NULL DEFAULT '[]'::jsonb,
            next_steps JSONB NOT NULL DEFAULT '[]'::jsonb,
            input_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
            feedback_status TEXT,
            feedback_note TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS data_sources (
            id SERIAL PRIMARY KEY,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            source TEXT NOT NULL,
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            status TEXT NOT NULL DEFAULT 'not_configured',
            config JSONB NOT NULL DEFAULT '{}'::jsonb,
            last_checked_at TIMESTAMPTZ,
            UNIQUE (tenant_id, source)
        );

        CREATE TABLE IF NOT EXISTS audit_log (
            id SERIAL PRIMARY KEY,
            tenant_id INTEGER REFERENCES tenants(id) ON DELETE SET NULL,
            user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            action TEXT NOT NULL,
            entity_type TEXT,
            entity_id TEXT,
            metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS scrape_jobs (
            id TEXT PRIMARY KEY,
            tenant_id INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            job_type TEXT NOT NULL DEFAULT 'price_scrape',
            status TEXT NOT NULL DEFAULT 'queued',
            message TEXT NOT NULL DEFAULT '',
            completed INTEGER NOT NULL DEFAULT 0,
            total INTEGER NOT NULL DEFAULT 0,
            current_hotel TEXT,
            date_of_stay DATE,
            result JSONB,
            error TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            started_at TIMESTAMPTZ,
            finished_at TIMESTAMPTZ
        );
        """
    )
    for role in ROLES:
        cur.execute(
            """
            INSERT INTO roles (name, description)
            VALUES (%s, %s)
            ON CONFLICT (name) DO NOTHING
            """,
            (role, role.title()),
        )
    cur.execute(
        """
        INSERT INTO users (email, full_name, password_hash)
        VALUES (%s, %s, %s)
        ON CONFLICT (email) DO NOTHING
        """,
        (DEFAULT_ADMIN_EMAIL, "Hinsig Admin", hash_password(DEFAULT_ADMIN_PASSWORD)),
    )
    cur.execute("SELECT id FROM users WHERE email=%s", (DEFAULT_ADMIN_EMAIL,))
    admin_id = cur.fetchone()[0]
    cur.execute(
        """
        INSERT INTO tenant_users (tenant_id, user_id, role)
        VALUES (1, %s, 'admin')
        ON CONFLICT (tenant_id, user_id) DO UPDATE SET role='admin', active=TRUE
        """,
        (admin_id,),
    )
    for source in ("trivago", "booking", "google_hotels"):
        status = "active" if source == "trivago" else "planned"
        cur.execute(
            """
            INSERT INTO data_sources (tenant_id, source, enabled, status)
            VALUES (1, %s, %s, %s)
            ON CONFLICT (tenant_id, source) DO NOTHING
            """,
            (source, source == "trivago", status),
        )
    conn.commit()
    cur.close()
    conn.close()


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        scheme, salt, expected = password_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
        return hmac.compare_digest(digest, expected)
    except Exception:
        return False


def login(email: str, password: str, tenant_id: int = 1) -> dict[str, Any]:
    ensure_saas_schema()
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT u.id, u.email, u.full_name, u.password_hash, tu.role, tu.tenant_id
          FROM users u
          JOIN tenant_users tu ON tu.user_id=u.id
         WHERE lower(u.email)=lower(%s)
           AND u.active=TRUE
           AND tu.active=TRUE
           AND tu.tenant_id=%s
         LIMIT 1
        """,
        (email, tenant_id),
    )
    row = cur.fetchone()
    if not row or not verify_password(password, row[3]):
        cur.close()
        conn.close()
        return {"ok": False, "error": "Invalid email or password"}
    token = secrets.token_urlsafe(32)
    expires_at = dt.datetime.now(dt.UTC) + dt.timedelta(days=14)
    cur.execute(
        """
        INSERT INTO auth_sessions (token, user_id, tenant_id, expires_at)
        VALUES (%s, %s, %s, %s)
        """,
        (token, row[0], tenant_id, expires_at),
    )
    conn.commit()
    cur.close()
    conn.close()
    log_audit(tenant_id, row[0], "login", "user", str(row[0]))
    return {"ok": True, "token": token, "user": _user_payload(row), "expires_at": expires_at.isoformat()}


def current_user(token: str | None) -> dict[str, Any] | None:
    ensure_saas_schema()
    if not token:
        return _default_context() if settings.allow_demo_auth_bypass else None
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT u.id, u.email, u.full_name, u.password_hash, tu.role, s.tenant_id
          FROM auth_sessions s
          JOIN users u ON u.id=s.user_id
          JOIN tenant_users tu ON tu.user_id=u.id AND tu.tenant_id=s.tenant_id
         WHERE s.token=%s
           AND s.expires_at > NOW()
           AND u.active=TRUE
           AND tu.active=TRUE
        """,
        (token,),
    )
    row = cur.fetchone()
    cur.close()
    conn.close()
    if not row:
        return None
    return _user_payload(row)


def logout(token: str | None) -> dict[str, Any]:
    if not token:
        return {"ok": True}
    ensure_saas_schema()
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute("DELETE FROM auth_sessions WHERE token=%s", (token,))
    conn.commit()
    cur.close()
    conn.close()
    return {"ok": True}


def list_users(tenant_id: int) -> list[dict[str, Any]]:
    ensure_saas_schema()
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT u.id, u.email, u.full_name, tu.role, u.active, tu.created_at
          FROM tenant_users tu
          JOIN users u ON u.id=tu.user_id
         WHERE tu.tenant_id=%s
         ORDER BY u.id
        """,
        (tenant_id,),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [
        {
            "id": row[0],
            "email": row[1],
            "full_name": row[2],
            "role": row[3],
            "active": row[4],
            "created_at": row[5].isoformat() if row[5] else None,
        }
        for row in rows
    ]


def create_user(tenant_id: int, email: str, full_name: str, role: str, password: str) -> dict[str, Any]:
    ensure_saas_schema()
    role = role if role in ROLES else "analyst"
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO users (email, full_name, password_hash)
        VALUES (%s, %s, %s)
        ON CONFLICT (email) DO UPDATE SET full_name=EXCLUDED.full_name, updated_at=NOW()
        RETURNING id
        """,
        (email.strip().lower(), full_name.strip(), hash_password(password)),
    )
    user_id = cur.fetchone()[0]
    cur.execute(
        """
        INSERT INTO tenant_users (tenant_id, user_id, role, active)
        VALUES (%s, %s, %s, TRUE)
        ON CONFLICT (tenant_id, user_id) DO UPDATE SET role=EXCLUDED.role, active=TRUE
        """,
        (tenant_id, user_id, role),
    )
    conn.commit()
    cur.close()
    conn.close()
    log_audit(tenant_id, None, "user.create", "user", str(user_id), {"email": email, "role": role})
    return {"ok": True, "user_id": user_id}


def patch_user(tenant_id: int, user_id: int, role: str | None = None, active: bool | None = None) -> dict[str, Any]:
    ensure_saas_schema()
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    if role in ROLES:
        cur.execute("UPDATE tenant_users SET role=%s WHERE tenant_id=%s AND user_id=%s", (role, tenant_id, user_id))
    if active is not None:
        cur.execute("UPDATE tenant_users SET active=%s WHERE tenant_id=%s AND user_id=%s", (active, tenant_id, user_id))
    conn.commit()
    cur.close()
    conn.close()
    log_audit(tenant_id, None, "user.patch", "user", str(user_id), {"role": role, "active": active})
    return {"ok": True, "user_id": user_id}


def tenant_current(tenant_id: int) -> dict[str, Any]:
    ensure_saas_schema()
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute("SELECT id, name, slug, timezone, currency, subscription FROM tenants WHERE id=%s", (tenant_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()
    if not row:
        return {"ok": False, "error": "Tenant not found"}
    return {
        "ok": True,
        "tenant": {
            "id": row[0],
            "name": row[1],
            "slug": row[2],
            "timezone": row[3],
            "currency": row[4],
            "subscription": row[5],
        },
    }


def system_health() -> dict[str, Any]:
    ensure_saas_schema()
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    counts = {}
    for table in ("tenants", "users", "hotels", "price_snapshots", "daily_snapshot", "data_imports", "ai_recommendations"):
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        counts[table] = cur.fetchone()[0]
    cur.execute("SELECT source, enabled, status FROM data_sources WHERE tenant_id=1 ORDER BY source")
    sources = [{"source": r[0], "enabled": r[1], "status": r[2]} for r in cur.fetchall()]
    cur.close()
    conn.close()
    return {"ok": True, "counts": counts, "sources": sources}


def audit_logs(tenant_id: int, limit: int = 100) -> list[dict[str, Any]]:
    ensure_saas_schema()
    cfg = db_config()
    db = legacy_module("db")
    conn = db.get_conn(cfg)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, user_id, action, entity_type, entity_id, metadata, created_at
          FROM audit_log
         WHERE tenant_id=%s OR tenant_id IS NULL
         ORDER BY created_at DESC
         LIMIT %s
        """,
        (tenant_id, max(1, min(limit, 200))),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [
        {
            "id": r[0],
            "user_id": r[1],
            "action": r[2],
            "entity_type": r[3],
            "entity_id": r[4],
            "metadata": r[5] or {},
            "created_at": r[6].isoformat() if r[6] else None,
        }
        for r in rows
    ]


def log_audit(
    tenant_id: int | None,
    user_id: int | None,
    action: str,
    entity_type: str | None = None,
    entity_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    try:
        ensure_saas_schema()
        cfg = db_config()
        db = legacy_module("db")
        conn = db.get_conn(cfg)
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO audit_log (tenant_id, user_id, action, entity_type, entity_id, metadata)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (tenant_id, user_id, action, entity_type, entity_id, json.dumps(metadata or {})),
        )
        conn.commit()
        cur.close()
        conn.close()
    except Exception:
        pass


def _default_context() -> dict[str, Any]:
    return {
        "id": 1,
        "email": DEFAULT_ADMIN_EMAIL,
        "full_name": "Hinsig Admin",
        "role": "admin",
        "tenant_id": 1,
        "dev_mode": True,
    }


def _user_payload(row: tuple) -> dict[str, Any]:
    return {
        "id": row[0],
        "email": row[1],
        "full_name": row[2],
        "role": row[4],
        "tenant_id": row[5],
    }
