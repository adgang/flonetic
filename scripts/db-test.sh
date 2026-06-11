#!/usr/bin/env bash
set -euo pipefail

APP_DB_URL="${FLONETIC_APP_DATABASE_URL:-postgresql://flonetic_admin:flonetic_password@127.0.0.1:5433/flonetic_app?sslmode=prefer}"
WAREHOUSE_DB_URL="${FLONETIC_WAREHOUSE_DATABASE_URL:-postgresql://flonetic_admin:flonetic_password@127.0.0.1:5433/flonetic_warehouse?sslmode=prefer}"

case "${1:-all}" in
  app)
    uv run python -m flonetic_server.db_probe app
    ;;
  login-app)
    psql "$APP_DB_URL"
    ;;
  tenants)
    uv run python -m flonetic_server.db_probe tenants
    ;;
  warehouse)
    uv run python -m flonetic_server.db_probe warehouse
    ;;
  login-warehouse)
    psql "$WAREHOUSE_DB_URL"
    ;;
  warehouse-schemas)
    uv run python -m flonetic_server.db_probe warehouse-schemas
    ;;
  all)
    uv run python -m flonetic_server.db_probe all
    ;;
  *)
    echo "Usage: $0 {all|app|login-app|tenants|warehouse|login-warehouse|warehouse-schemas}" >&2
    exit 2
    ;;
esac
