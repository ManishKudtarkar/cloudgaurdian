-- CloudGuardian AI - PostgreSQL Initialisation Script
-- Creates all tables, indexes, and seed data

-- Enable extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";  -- for full-text search on logs

-- ============================
-- Users & Auth
-- ============================
CREATE TABLE IF NOT EXISTS users (
    id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name        VARCHAR(255) NOT NULL,
    email       VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role        VARCHAR(50) NOT NULL DEFAULT 'viewer'
                CHECK (role IN ('admin', 'sre', 'devops', 'viewer')),
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);

-- ============================
-- Incidents
-- ============================
CREATE TABLE IF NOT EXISTS incidents (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    incident_number SERIAL UNIQUE,
    title           VARCHAR(500) NOT NULL,
    description     TEXT,
    severity        VARCHAR(20) NOT NULL DEFAULT 'medium'
                    CHECK (severity IN ('critical', 'high', 'medium', 'low')),
    status          VARCHAR(30) NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'investigating', 'remediating', 'resolved', 'closed')),
    service         VARCHAR(255),
    root_cause      TEXT,
    resolution      TEXT,
    assigned_to     UUID REFERENCES users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at     TIMESTAMPTZ,
    ttd_seconds     INTEGER,  -- time to detect
    ttr_seconds     INTEGER   -- time to resolve
);

CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents(status);
CREATE INDEX IF NOT EXISTS idx_incidents_severity ON incidents(severity);
CREATE INDEX IF NOT EXISTS idx_incidents_service ON incidents(service);
CREATE INDEX IF NOT EXISTS idx_incidents_created ON incidents(created_at DESC);

-- ============================
-- Alerts
-- ============================
CREATE TABLE IF NOT EXISTS alerts (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    incident_id     UUID REFERENCES incidents(id),
    service         VARCHAR(255) NOT NULL,
    alert_type      VARCHAR(100) NOT NULL,
    message         TEXT NOT NULL,
    severity        VARCHAR(20) NOT NULL DEFAULT 'medium',
    status          VARCHAR(20) NOT NULL DEFAULT 'firing'
                    CHECK (status IN ('firing', 'resolved', 'silenced')),
    metric_value    FLOAT,
    threshold_value FLOAT,
    source          VARCHAR(100),  -- prometheus, cloudwatch, custom
    fired_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at     TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_alerts_service ON alerts(service);
CREATE INDEX IF NOT EXISTS idx_alerts_status ON alerts(status);
CREATE INDEX IF NOT EXISTS idx_alerts_fired ON alerts(fired_at DESC);

-- ============================
-- Metrics (time-series store)
-- ============================
CREATE TABLE IF NOT EXISTS metrics (
    id              BIGSERIAL PRIMARY KEY,
    service         VARCHAR(255) NOT NULL,
    metric_name     VARCHAR(100) NOT NULL,
    metric_value    FLOAT NOT NULL,
    labels          JSONB DEFAULT '{}',
    timestamp       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_metrics_service_time ON metrics(service, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_metrics_name ON metrics(metric_name);

-- Partition metrics by month for scalability (production)
-- CREATE TABLE metrics_2026_06 PARTITION OF metrics FOR VALUES FROM ('2026-06-01') TO ('2026-07-01');

-- ============================
-- RCA Results
-- ============================
CREATE TABLE IF NOT EXISTS rca_results (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    incident_id     UUID REFERENCES incidents(id),
    root_cause      TEXT NOT NULL,
    confidence      FLOAT NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    recommendation  TEXT,
    evidence        JSONB DEFAULT '[]',
    model_used      VARCHAR(100),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================
-- Remediation Executions
-- ============================
CREATE TABLE IF NOT EXISTS remediation_executions (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    execution_id    VARCHAR(50) UNIQUE NOT NULL,
    incident_id     UUID REFERENCES incidents(id),
    action          VARCHAR(100) NOT NULL,
    service         VARCHAR(255) NOT NULL,
    status          VARCHAR(30) NOT NULL DEFAULT 'executed'
                    CHECK (status IN ('executed', 'pending_approval', 'approved', 'rejected', 'failed')),
    params          JSONB DEFAULT '{}',
    result          JSONB DEFAULT '{}',
    requested_by    VARCHAR(255),
    approved_by     VARCHAR(255),
    executed_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_remediations_incident ON remediation_executions(incident_id);
CREATE INDEX IF NOT EXISTS idx_remediations_executed ON remediation_executions(executed_at DESC);

-- ============================
-- Audit Log
-- ============================
CREATE TABLE IF NOT EXISTS audit_log (
    id          BIGSERIAL PRIMARY KEY,
    user_id     UUID REFERENCES users(id),
    action      VARCHAR(255) NOT NULL,
    resource    VARCHAR(255),
    resource_id VARCHAR(255),
    details     JSONB DEFAULT '{}',
    ip_address  INET,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_log(user_id);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at DESC);

-- ============================
-- Service Registry
-- ============================
CREATE TABLE IF NOT EXISTS services (
    id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name        VARCHAR(255) UNIQUE NOT NULL,
    team        VARCHAR(255),
    environment VARCHAR(50) NOT NULL DEFAULT 'production',
    status      VARCHAR(20) NOT NULL DEFAULT 'healthy'
                CHECK (status IN ('healthy', 'degraded', 'down', 'maintenance')),
    dependencies JSONB DEFAULT '[]',
    metadata    JSONB DEFAULT '{}',
    registered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================
-- Seed Data
-- ============================
INSERT INTO users (name, email, password_hash, role)
VALUES
    ('Admin User', 'admin@cloudguardian.ai', '$2b$12$placeholder_hash_admin', 'admin'),
    ('SRE Engineer', 'sre@cloudguardian.ai', '$2b$12$placeholder_hash_sre', 'sre')
ON CONFLICT (email) DO NOTHING;

INSERT INTO services (name, team, environment, status)
VALUES
    ('api-gateway', 'platform', 'production', 'healthy'),
    ('auth-service', 'platform', 'production', 'healthy'),
    ('payment-service', 'payments', 'production', 'healthy'),
    ('notification-service', 'platform', 'production', 'healthy'),
    ('telemetry-service', 'observability', 'production', 'healthy'),
    ('log-analytics-service', 'observability', 'production', 'healthy'),
    ('anomaly-detection-service', 'ml', 'production', 'healthy'),
    ('rca-service', 'ml', 'production', 'healthy'),
    ('remediation-service', 'platform', 'production', 'healthy')
ON CONFLICT (name) DO NOTHING;
