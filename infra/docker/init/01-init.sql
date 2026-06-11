-- Initial setup for the Flonetic Postgres databases

-- Create a separate database for Flonetic-owned application state.
SELECT 'CREATE DATABASE flonetic_app OWNER flonetic_admin'
WHERE NOT EXISTS (
  SELECT FROM pg_database WHERE datname = 'flonetic_app'
)
\gexec

-- Create schemas for raw Fivetran data and dbt transformed data
CREATE SCHEMA IF NOT EXISTS fivetran_raw;
CREATE SCHEMA IF NOT EXISTS dbt_analytics;

-- Give our admin user full access to these schemas
GRANT ALL PRIVILEGES ON SCHEMA fivetran_raw TO flonetic_admin;
GRANT ALL PRIVILEGES ON SCHEMA dbt_analytics TO flonetic_admin;

\connect flonetic_app

-- Keep application-owned tables separate from default/public objects.
CREATE SCHEMA IF NOT EXISTS app_state AUTHORIZATION flonetic_admin;
GRANT ALL PRIVILEGES ON DATABASE flonetic_app TO flonetic_admin;
GRANT ALL PRIVILEGES ON SCHEMA app_state TO flonetic_admin;

CREATE TABLE IF NOT EXISTS app_state.tenants (
  table_id BIGSERIAL PRIMARY KEY,
  tenant_id TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  segment TEXT NOT NULL,
  owner_name TEXT NOT NULL,
  owner_email TEXT NOT NULL,
  stores JSONB NOT NULL DEFAULT '[]'::jsonb,
  simulate BOOLEAN,
  fivetran_group_id TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  owner_created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

GRANT ALL PRIVILEGES ON TABLE app_state.tenants TO flonetic_admin;
GRANT USAGE, SELECT ON SEQUENCE app_state.tenants_table_id_seq TO flonetic_admin;
