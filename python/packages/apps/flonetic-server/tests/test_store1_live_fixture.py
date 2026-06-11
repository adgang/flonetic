import asyncio
import os

import pytest
from dotenv import find_dotenv, load_dotenv


load_dotenv(find_dotenv(".env", usecwd=True), override=False)
load_dotenv(find_dotenv(".env.development", usecwd=True), override=False)


pytestmark = pytest.mark.skipif(
    os.getenv("FLONETIC_RUN_STORE1_FIXTURE_TESTS") != "1",
    reason="store1 fixture tests mutate the configured app database and live setup path",
)


STORE1_TENANT_ID = "store1"
STORE1_SHOP_DOMAIN = "yesbero.myshopify.com"
STORE1_DATABASE_URL = (
    "postgresql://flonetic_admin:flonetic_password@127.0.0.1:5432/flonetic_app"
)


def _database_url() -> str:
    database_url = os.getenv("FLONETIC_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not database_url:
        pytest.fail(
            "Set FLONETIC_DATABASE_URL before running store1 fixture tests. "
            f"For local Docker Postgres use: {STORE1_DATABASE_URL}"
        )
    return database_url


def _store1_runtime(database_url: str):
    from flonetic_server.tenant_db import TenantDatabase
    from flonetic_server.tenants import create_tenant_runtime, runtime_from_record

    db = TenantDatabase(database_url)
    record = db.get_tenant(STORE1_TENANT_ID)
    if record:
        return db, runtime_from_record(record)

    runtime = create_tenant_runtime(
        STORE1_TENANT_ID,
        "Store1",
        "Shopify merchant",
        "Store1 Owner",
        "owner@store1.com",
        [
            {
                "id": "store1-primary",
                "name": "Store1",
                "region": "Primary market",
                "service": "shopify",
                "shop_domain": STORE1_SHOP_DOMAIN,
                "connection_id": "shopify_store1",
            }
        ],
        simulate=False,
    )
    return db, runtime_from_record(db.create_tenant(runtime))


def test_01_setup_store1_yesbero_fixture_and_live_group_source(monkeypatch):
    """Create persistent store1 and provision its live group/source path."""
    database_url = _database_url()
    monkeypatch.setenv("FLONETIC_DATABASE_URL", database_url)

    from flonetic_server.routes.fivetran import ensure_live_connection
    from flonetic_server.tenants import store_public_view

    db, runtime = _store1_runtime(database_url)
    assert runtime["id"] == STORE1_TENANT_ID
    assert runtime["table_id"] is not None
    assert runtime["stores"][0]["shop_domain"] == STORE1_SHOP_DOMAIN
    assert runtime["stores"][0]["connection_id"] == "shopify_store1"

    fivetran_connection_id = asyncio.run(ensure_live_connection(runtime, "shopify_store1"))
    record = db.get_tenant(STORE1_TENANT_ID)
    assert record is not None
    persisted_runtime = runtime_from_record_for_test(record)

    assert persisted_runtime["table_id"] == runtime["table_id"]
    assert persisted_runtime["fivetran_group_id"]
    assert persisted_runtime["stores"][0]["fivetran_connection_id"] == fivetran_connection_id

    public_store = store_public_view(persisted_runtime, persisted_runtime["stores"][0])
    assert public_store["shop_domain"] == STORE1_SHOP_DOMAIN
    assert public_store["fivetran_connection_id"] == fivetran_connection_id


def test_02_cleanup_store1_fixture_state_but_keep_tenant_id(monkeypatch):
    """Clear mutable live fixture ids while preserving store1 and its stable table id."""
    database_url = _database_url()
    monkeypatch.setenv("FLONETIC_DATABASE_URL", database_url)

    from flonetic_server.tenant_db import TenantDatabase
    from flonetic_server.tenants import runtime_from_record

    db = TenantDatabase(database_url)
    record = db.get_tenant(STORE1_TENANT_ID)
    assert record is not None, "Run setup test first; store1 must exist before cleanup."
    original_table_id = record["table_id"]
    runtime = runtime_from_record(record)

    cleaned_stores = []
    for store in runtime["stores"]:
        cleaned_store = dict(store)
        cleaned_store.pop("fivetran_connection_id", None)
        cleaned_stores.append(cleaned_store)

    db.update_stores(STORE1_TENANT_ID, cleaned_stores)
    with db.connect() as conn:
        conn.execute(
            """
            UPDATE app_state.tenants
            SET fivetran_group_id = NULL, updated_at = now()
            WHERE tenant_id = %s
            """,
            (STORE1_TENANT_ID,),
        )

    cleaned_record = db.get_tenant(STORE1_TENANT_ID)
    assert cleaned_record is not None
    assert cleaned_record["table_id"] == original_table_id
    assert cleaned_record["id"] == STORE1_TENANT_ID
    assert cleaned_record["fivetran_group_id"] is None
    cleaned_runtime = runtime_from_record(cleaned_record)
    assert cleaned_runtime["stores"][0]["shop_domain"] == STORE1_SHOP_DOMAIN
    assert "fivetran_connection_id" not in cleaned_runtime["stores"][0]


def runtime_from_record_for_test(record):
    from flonetic_server.tenants import runtime_from_record

    return runtime_from_record(record)
