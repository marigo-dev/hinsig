-- ============================================================
--  Trivago Revenue Intelligence — PostgreSQL Schema
--  Multi-tenant SaaS ready
--  Run once: psql -U postgres -d trivago_bot -f schema.sql
-- ============================================================

-- ── TENANTS ──────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS tenants (
    id           SERIAL PRIMARY KEY,
    name         VARCHAR(100) NOT NULL,
    slug         VARCHAR(60)  UNIQUE NOT NULL,
    subscription VARCHAR(20)  DEFAULT 'trial',
    timezone     VARCHAR(50)  DEFAULT 'Europe/Istanbul',
    currency     CHAR(3)      DEFAULT 'TRY',
    active       BOOLEAN      DEFAULT TRUE,
    created_at   TIMESTAMPTZ  DEFAULT NOW()
);

-- Default tenant (single-hotel mode)
INSERT INTO tenants (name, slug, subscription)
VALUES ('Ibis Styles Ankara', 'ibis-styles-ankara', 'pro')
ON CONFLICT (slug) DO NOTHING;

-- ── HOTELS ───────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS hotels (
    id               SERIAL PRIMARY KEY,
    tenant_id        INTEGER      REFERENCES tenants(id) ON DELETE CASCADE,
    name             VARCHAR(150) NOT NULL,
    city             VARCHAR(80)  DEFAULT 'Ankara',
    country          CHAR(2)      DEFAULT 'TR',
    star_rating      SMALLINT     CHECK (star_rating BETWEEN 1 AND 5),
    quality_score    NUMERIC(4,1) CHECK (quality_score BETWEEN 1 AND 10),
    trivago_id       VARCHAR(60),
    trivago_slug     VARCHAR(250),
    is_own_property  BOOLEAN      DEFAULT FALSE,
    active           BOOLEAN      DEFAULT TRUE,
    created_at       TIMESTAMPTZ  DEFAULT NOW(),
    UNIQUE (tenant_id, name)
);

CREATE INDEX IF NOT EXISTS idx_hotels_tenant ON hotels(tenant_id);
CREATE INDEX IF NOT EXISTS idx_hotels_own    ON hotels(tenant_id, is_own_property);

CREATE TABLE IF NOT EXISTS hotel_catalog_exclusions (
    tenant_id   INTEGER     NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    hotel_name  TEXT        NOT NULL,
    deleted_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, hotel_name)
);

-- ── COMPETITOR SETS ───────────────────────────────────────────
CREATE TABLE IF NOT EXISTS competitor_sets (
    id              SERIAL PRIMARY KEY,
    tenant_id       INTEGER      REFERENCES tenants(id) ON DELETE CASCADE,
    own_hotel_id    INTEGER      REFERENCES hotels(id)  ON DELETE CASCADE,
    competitor_id   INTEGER      REFERENCES hotels(id)  ON DELETE CASCADE,
    weight          NUMERIC(3,2) DEFAULT 1.0
        CHECK (weight BETWEEN 0.1 AND 3.0),
    added_at        TIMESTAMPTZ  DEFAULT NOW(),
    UNIQUE (own_hotel_id, competitor_id)
);

-- ── SCRAPE SESSIONS ───────────────────────────────────────────
CREATE TABLE IF NOT EXISTS scrape_sessions (
    id              SERIAL PRIMARY KEY,
    tenant_id       INTEGER      REFERENCES tenants(id),
    source          VARCHAR(30)  DEFAULT 'trivago',
    started_at      TIMESTAMPTZ  DEFAULT NOW(),
    finished_at     TIMESTAMPTZ,
    status          VARCHAR(20)  DEFAULT 'running',
    hotels_scraped  SMALLINT     DEFAULT 0,
    error_count     SMALLINT     DEFAULT 0,
    error_message   TEXT,
    triggered_by    VARCHAR(20)  DEFAULT 'manual'
);

CREATE INDEX IF NOT EXISTS idx_sessions_tenant ON scrape_sessions(tenant_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_sessions_status  ON scrape_sessions(status);

-- ── PRICE SNAPSHOTS ───────────────────────────────────────────
CREATE TABLE IF NOT EXISTS price_snapshots (
    id            BIGSERIAL    PRIMARY KEY,
    session_id    INTEGER      REFERENCES scrape_sessions(id) ON DELETE CASCADE,
    hotel_id      INTEGER      REFERENCES hotels(id),
    date_of_stay  DATE         NOT NULL,
    scraped_at    TIMESTAMPTZ  DEFAULT NOW(),
    price         NUMERIC(10,2),
    currency      CHAR(3)      DEFAULT 'TRY',
    room_type     VARCHAR(80)  DEFAULT 'standard',
    availability  VARCHAR(20)  DEFAULT 'available',
    source        VARCHAR(30)  DEFAULT 'trivago',
    raw_text      VARCHAR(60),
    is_valid      BOOLEAN      DEFAULT TRUE
);

CREATE INDEX IF NOT EXISTS idx_snap_hotel_date  ON price_snapshots(hotel_id, date_of_stay);
CREATE INDEX IF NOT EXISTS idx_snap_session     ON price_snapshots(session_id);
CREATE INDEX IF NOT EXISTS idx_snap_scraped     ON price_snapshots(scraped_at DESC);
CREATE INDEX IF NOT EXISTS idx_snap_valid       ON price_snapshots(is_valid, date_of_stay)
    WHERE is_valid = TRUE;

-- ── PRICE RECOMMENDATIONS ─────────────────────────────────────
CREATE TABLE IF NOT EXISTS price_recommendations (
    id                   SERIAL PRIMARY KEY,
    tenant_id            INTEGER      REFERENCES tenants(id),
    hotel_id             INTEGER      REFERENCES hotels(id),
    session_id           INTEGER      REFERENCES scrape_sessions(id),
    date_of_stay         DATE         NOT NULL,
    recommended_price    NUMERIC(10,2),
    current_price        NUMERIC(10,2),
    market_avg           NUMERIC(10,2),
    market_min           NUMERIC(10,2),
    market_max           NUMERIC(10,2),
    position_pct         SMALLINT,
    occupancy_pct        SMALLINT,
    confidence           NUMERIC(3,2),
    strategy             VARCHAR(30),
    factors              JSONB,
    warnings             JSONB,
    created_at           TIMESTAMPTZ  DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_recs_hotel_date ON price_recommendations(hotel_id, date_of_stay DESC);

-- ── ALERTS ───────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS alerts (
    id           SERIAL PRIMARY KEY,
    tenant_id    INTEGER      REFERENCES tenants(id),
    hotel_id     INTEGER      REFERENCES hotels(id),
    alert_type   VARCHAR(40)  NOT NULL,
    date_of_stay DATE,
    old_price    NUMERIC(10,2),
    new_price    NUMERIC(10,2),
    change_pct   NUMERIC(5,2),
    message      TEXT,
    severity     VARCHAR(10)  DEFAULT 'warning',
    is_read      BOOLEAN      DEFAULT FALSE,
    created_at   TIMESTAMPTZ  DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_alerts_tenant   ON alerts(tenant_id, is_read, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_alerts_unread   ON alerts(tenant_id) WHERE is_read = FALSE;

-- ── DAILY SNAPSHOT (Booking Pace) ────────────────────────────
CREATE TABLE IF NOT EXISTS daily_snapshot (
    id            SERIAL PRIMARY KEY,
    tenant_id     INTEGER     DEFAULT 1,
    snapshot_date DATE        NOT NULL,
    check_date    DATE        NOT NULL,
    otb_rooms     INTEGER     NOT NULL,
    total_rooms   INTEGER     DEFAULT 119,
    otb_revenue   NUMERIC(12,2) DEFAULT 0,
    adr           NUMERIC(10,2) DEFAULT 0,
    source        VARCHAR(20) DEFAULT 'manual',
    created_at    TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (tenant_id, snapshot_date, check_date)
);

CREATE INDEX IF NOT EXISTS idx_snap_check ON daily_snapshot(tenant_id, check_date, snapshot_date DESC);
CREATE INDEX IF NOT EXISTS idx_snap_snap  ON daily_snapshot(tenant_id, snapshot_date);
