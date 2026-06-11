#!/usr/bin/env bash
set -euo pipefail

export FLONETIC_RUN_STORE1_FIXTURE_TESTS=1
export FLONETIC_DATABASE_URL="${FLONETIC_DATABASE_URL:-postgresql://flonetic_admin:flonetic_password@127.0.0.1:5433/flonetic_app?sslmode=require}"

./.venv/bin/python -m pytest \
  python/packages/apps/flonetic-server/tests/test_store1_live_fixture.py::test_01_setup_store1_yesbero_fixture_and_live_group_source \
  -q
