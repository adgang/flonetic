-- Initial setup for the Flonetic Postgres Data Warehouse

-- Create schemas for raw Fivetran data and dbt transformed data
CREATE SCHEMA IF NOT EXISTS fivetran_raw;
CREATE SCHEMA IF NOT EXISTS dbt_analytics;

-- Give our admin user full access to these schemas
GRANT ALL PRIVILEGES ON SCHEMA fivetran_raw TO flonetic_admin;
GRANT ALL PRIVILEGES ON SCHEMA dbt_analytics TO flonetic_admin;
