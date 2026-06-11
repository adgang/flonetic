#!/usr/bin/env bash
set -euo pipefail

APP_DB_URL="${FLONETIC_APP_DATABASE_URL:-postgresql://flonetic_admin:flonetic_password@127.0.0.1:5433/flonetic_app?sslmode=require}"
WAREHOUSE_DB_URL="${FLONETIC_WAREHOUSE_DATABASE_URL:-postgresql://flonetic_admin:flonetic_password@127.0.0.1:5433/flonetic_warehouse?sslmode=require}"

case "${1:-all}" in
  app)
    psql "$APP_DB_URL" -c "select current_database(), current_user;"
    ;;
  tenants)
    psql "$APP_DB_URL" -c "select table_id, tenant_id, name, fivetran_group_id from app_state.tenants order by table_id;"
    ;;
  warehouse)
    psql "$WAREHOUSE_DB_URL" -c "select current_database(), current_user;"
    ;;
  warehouse-schemas)
    psql "$WAREHOUSE_DB_URL" -c "select schema_name from information_schema.schemata where schema_name in ('fivetran_raw', 'dbt_analytics') order by schema_name;"
    ;;
  all)
    "$0" app
    "$0" tenants
    "$0" warehouse
    "$0" warehouse-schemas
    ;;
  *)
    echo "Usage: $0 {all|app|tenants|warehouse|warehouse-schemas}" >&2
    exit 2
    ;;
esac
