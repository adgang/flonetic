import json
import os
from datetime import datetime
from typing import Any, Dict, Iterable, Optional


TENANT_TABLE_SQL = """
CREATE SCHEMA IF NOT EXISTS app_state;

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
"""


def configured_database_url() -> Optional[str]:
    return (os.getenv("FLONETIC_DATABASE_URL") or os.getenv("DATABASE_URL") or "").strip() or None


def _load_psycopg():
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as e:
        raise RuntimeError(
            "Postgres tenant persistence is configured, but psycopg is not installed. "
            "Install the flonetic-server dependencies before starting with DATABASE_URL."
        ) from e
    return psycopg, dict_row


def _json_stores(stores: Any) -> list[dict[str, Any]]:
    if isinstance(stores, str):
        return json.loads(stores)
    if isinstance(stores, list):
        return stores
    return list(stores or [])


def _isoformat(value: Any) -> Optional[str]:
    if isinstance(value, datetime):
        return value.isoformat().replace("+00:00", "Z")
    if value is None:
        return None
    return str(value)


class TenantDatabase:
    def __init__(self, database_url: str):
        self.database_url = database_url
        self._psycopg, self._dict_row = _load_psycopg()
        self.ensure_schema()

    def connect(self):
        return self._psycopg.connect(self.database_url, row_factory=self._dict_row)

    def ensure_schema(self) -> None:
        with self.connect() as conn:
            for statement in TENANT_TABLE_SQL.split(";"):
                statement = statement.strip()
                if statement:
                    conn.execute(statement)

    def list_tenants(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT table_id, tenant_id, name, segment, owner_name, owner_email, stores,
                       simulate, fivetran_group_id, created_at, owner_created_at
                FROM app_state.tenants
                ORDER BY table_id
                """
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def get_tenant(self, tenant_id: str) -> Optional[dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT table_id, tenant_id, name, segment, owner_name, owner_email, stores,
                       simulate, fivetran_group_id, created_at, owner_created_at
                FROM app_state.tenants
                WHERE tenant_id = %s
                """,
                (tenant_id,),
            ).fetchone()
        return self._row_to_record(row) if row else None

    def create_tenant(self, record: dict[str, Any]) -> dict[str, Any]:
        owner = record["owner"]
        with self.connect() as conn:
            row = conn.execute(
                """
                INSERT INTO app_state.tenants (
                    tenant_id, name, segment, owner_name, owner_email, stores, simulate,
                    fivetran_group_id, created_at, owner_created_at
                )
                VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)
                RETURNING table_id, tenant_id, name, segment, owner_name, owner_email, stores,
                          simulate, fivetran_group_id, created_at, owner_created_at
                """,
                (
                    record["id"],
                    record["name"],
                    record["segment"],
                    owner["name"],
                    owner["email"],
                    json.dumps(record.get("stores", [])),
                    record.get("simulate"),
                    record.get("fivetran_group_id"),
                    record.get("created_at"),
                    owner.get("created_at") or record.get("created_at"),
                ),
            ).fetchone()
        return self._row_to_record(row)

    def seed_missing_tenants(self, records: Iterable[dict[str, Any]]) -> None:
        for record in records:
            if self.get_tenant(record["id"]):
                continue
            self.create_tenant(record)

    def update_fivetran_group_id(self, tenant_id: str, fivetran_group_id: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE app_state.tenants
                SET fivetran_group_id = %s, updated_at = now()
                WHERE tenant_id = %s
                """,
                (fivetran_group_id, tenant_id),
            )

    def update_stores(self, tenant_id: str, stores: list[dict[str, Any]]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE app_state.tenants
                SET stores = %s::jsonb, updated_at = now()
                WHERE tenant_id = %s
                """,
                (json.dumps(stores), tenant_id),
            )

    def delete_tenant(self, tenant_id: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM app_state.tenants WHERE tenant_id = %s", (tenant_id,))

    def _row_to_record(self, row: dict[str, Any]) -> dict[str, Any]:
        return {
            "table_id": row["table_id"],
            "id": row["tenant_id"],
            "name": row["name"],
            "segment": row["segment"],
            "created_at": _isoformat(row["created_at"]),
            "owner": {
                "name": row["owner_name"],
                "email": row["owner_email"],
                "created_at": _isoformat(row["owner_created_at"]),
            },
            "stores": _json_stores(row["stores"]),
            "simulate": row["simulate"],
            "fivetran_group_id": row["fivetran_group_id"],
        }
