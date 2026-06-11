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
