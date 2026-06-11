from __future__ import annotations

import os

from dotenv import find_dotenv, load_dotenv

from flonetic_server.tenant_db import TenantDatabase
from flonetic_server.tenants import create_tenant_runtime, runtime_from_record


DEFAULT_DATABASE_URL = (
    "postgresql://flonetic_admin:flonetic_password@127.0.0.1:5433/flonetic_app?sslmode=require"
)


def load_environment() -> None:
    load_dotenv(find_dotenv(".env", usecwd=True), override=False)
    load_dotenv(find_dotenv(".env.development", usecwd=True), override=False)


def setup_store1() -> dict:
    load_environment()
    database_url = (
        os.getenv("FLONETIC_DATABASE_URL")
        or os.getenv("DATABASE_URL")
        or DEFAULT_DATABASE_URL
    )
    db = TenantDatabase(database_url)
    existing = db.get_tenant("store1")
    if existing:
        return runtime_from_record(existing)

    runtime = create_tenant_runtime(
        "store1",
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
                "shop_domain": "yesbero.myshopify.com",
                "connection_id": "shopify_store1",
            }
        ],
        simulate=False,
    )
    return runtime_from_record(db.create_tenant(runtime))


def main() -> None:
    runtime = setup_store1()
    print(
        "tenant ready: "
        f"id={runtime['id']} "
        f"table_id={runtime['table_id']} "
        f"owner={runtime['owner']['email']} "
        f"store={runtime['stores'][0]['shop_domain']}"
    )


if __name__ == "__main__":
    main()
