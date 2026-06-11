from __future__ import annotations

import argparse
import os
from typing import Sequence

from dotenv import find_dotenv, load_dotenv


DEFAULT_APP_DATABASE_URL = (
    "postgresql://flonetic_admin:flonetic_password@127.0.0.1:5433/flonetic_app?sslmode=prefer"
)
DEFAULT_WAREHOUSE_DATABASE_URL = (
    "postgresql://flonetic_admin:flonetic_password@127.0.0.1:5433/flonetic_warehouse?sslmode=prefer"
)


def load_environment() -> None:
    load_dotenv(find_dotenv(".env", usecwd=True), override=False)
    load_dotenv(find_dotenv(".env.development", usecwd=True), override=False)


def connect(database_url: str):
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(database_url, row_factory=dict_row)


def app_database_url() -> str:
    return os.getenv("FLONETIC_APP_DATABASE_URL") or os.getenv("FLONETIC_DATABASE_URL") or DEFAULT_APP_DATABASE_URL


def warehouse_database_url() -> str:
    return os.getenv("FLONETIC_WAREHOUSE_DATABASE_URL") or DEFAULT_WAREHOUSE_DATABASE_URL


def print_rows(rows: list[dict]) -> None:
    for row in rows:
        print(" | ".join(f"{key}={value}" for key, value in row.items()))


def run_probe(name: str) -> None:
    if name == "app":
        with connect(app_database_url()) as conn:
            print_rows(conn.execute("select current_database(), current_user").fetchall())
        return
    if name == "tenants":
        with connect(app_database_url()) as conn:
            print_rows(
                conn.execute(
                    "select table_id, tenant_id, name, fivetran_group_id from app_state.tenants order by table_id"
                ).fetchall()
            )
        return
    if name == "warehouse":
        with connect(warehouse_database_url()) as conn:
            print_rows(conn.execute("select current_database(), current_user").fetchall())
        return
    if name == "warehouse-schemas":
        with connect(warehouse_database_url()) as conn:
            print_rows(
                conn.execute(
                    """
                    select schema_name
                    from information_schema.schemata
                    where schema_name in ('fivetran_raw', 'dbt_analytics')
                    order by schema_name
                    """
                ).fetchall()
            )
        return
    if name == "all":
        for probe in ["app", "tenants", "warehouse", "warehouse-schemas"]:
            print(f"[{probe}]")
            run_probe(probe)
        return
    raise ValueError(f"Unknown probe: {name}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Probe local Flonetic databases.")
    parser.add_argument(
        "probe",
        choices=["all", "app", "tenants", "warehouse", "warehouse-schemas"],
        default="all",
        nargs="?",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    load_environment()
    args = build_parser().parse_args(argv)
    run_probe(args.probe)


if __name__ == "__main__":
    main()
