from __future__ import annotations

import os

from dotenv import find_dotenv, load_dotenv

from flonetic_server.tenant_db import TenantDatabase


DEFAULT_DATABASE_URL = (
    "postgresql://flonetic_admin:flonetic_password@127.0.0.1:5433/flonetic_app"
)


def main() -> None:
    load_dotenv(find_dotenv(".env", usecwd=True), override=False)
    load_dotenv(find_dotenv(".env.development", usecwd=True), override=False)

    database_url = (
        os.getenv("FLONETIC_DATABASE_URL")
        or os.getenv("DATABASE_URL")
        or DEFAULT_DATABASE_URL
    )
    print(f"database_url={database_url}")

    db = TenantDatabase(database_url)
    tenants = db.list_tenants()
    print(f"database ok; {len(tenants)} tenant(s)")
    for tenant in tenants:
        print(
            " - "
            f"{tenant['id']} "
            f"table_id={tenant['table_id']} "
            f"group={tenant.get('fivetran_group_id')}"
        )


if __name__ == "__main__":
    main()
