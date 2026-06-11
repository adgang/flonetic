import os
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from flonetic_server.simulator import FivetranSimulator
from flonetic_server.tenant_db import TenantDatabase, configured_database_url


DEFAULT_TENANT_ID = "northstar"
logger = logging.getLogger("flonetic.server")


def create_tenant_runtime(
    tenant_id: str,
    name: str,
    segment: str,
    owner_name: str,
    owner_email: str,
    stores: List[Dict[str, str]],
    simulate: Optional[bool] = None,
    fivetran_group_id: Optional[str] = None,
    table_id: Optional[int] = None,
    created_at: Optional[str] = None,
    owner_created_at: Optional[str] = None,
) -> Dict[str, Any]:
    has_live_credentials = bool(os.getenv("FIVETRAN_API_KEY") and os.getenv("FIVETRAN_API_SECRET"))
    now = created_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    owner_created_at = owner_created_at or now
    normalized_stores = []
    for store in stores:
        normalized_store = {
            "id": store["id"],
            "name": store["name"],
            "region": store.get("region") or "Primary market",
            "service": store.get("service") or "shopify",
            "shop_domain": store["shop_domain"],
            "connection_id": store["connection_id"],
            "created_at": store.get("created_at") or now,
        }
        if store.get("fivetran_connection_id"):
            normalized_store["fivetran_connection_id"] = store["fivetran_connection_id"]
        normalized_stores.append(normalized_store)
    return {
        "table_id": table_id,
        "id": tenant_id,
        "name": name,
        "segment": segment,
        "created_at": now,
        "owner": {
            "name": owner_name,
            "email": owner_email,
            "created_at": owner_created_at,
        },
        "stores": normalized_stores,
        "simulate": not has_live_credentials if simulate is None else simulate,
        "fivetran_api_key": os.getenv("FIVETRAN_API_KEY", ""),
        "fivetran_api_secret": os.getenv("FIVETRAN_API_SECRET", ""),
        "fivetran_group_id": fivetran_group_id,
        "gemini_api_key": os.getenv("GEMINI_API_KEY", ""),
        "simulator": FivetranSimulator(tenant_id=tenant_id, tenant_name=name),
    }


def runtime_from_record(record: Dict[str, Any]) -> Dict[str, Any]:
    owner = record["owner"]
    return create_tenant_runtime(
        record["id"],
        record["name"],
        record["segment"],
        owner["name"],
        owner["email"],
        record.get("stores", []),
        simulate=record.get("simulate"),
        fivetran_group_id=record.get("fivetran_group_id"),
        table_id=record.get("table_id"),
        created_at=record.get("created_at"),
        owner_created_at=owner.get("created_at"),
    )


tenants: Dict[str, Dict[str, Any]] = {
    "northstar": create_tenant_runtime(
        "northstar",
        "Northstar Outfitters",
        "DTC apparel brand",
        "Maya Rao",
        "maya@northstar.example",
        [
            {
                "id": "northstar-primary",
                "name": "Northstar Storefront",
                "region": "Primary market",
                "shop_domain": "northstar-primary.myshopify.com",
                "connection_id": "shopify_us",
            },
            {
                "id": "northstar-secondary",
                "name": "Northstar Outlet",
                "region": "Secondary market",
                "shop_domain": "northstar-secondary.myshopify.com",
                "connection_id": "shopify_eu",
            },
        ],
        simulate=True,
    ),
    "harbor": create_tenant_runtime(
        "harbor",
        "Harbor Home Goods",
        "Home goods merchant",
        "Arjun Mehta",
        "arjun@harborhome.example",
        [
            {
                "id": "harbor-main",
                "name": "Harbor Home Goods",
                "region": "Primary market",
                "shop_domain": "harbor-home.myshopify.com",
                "connection_id": "shopify_us",
            },
            {
                "id": "harbor-outlet",
                "name": "Harbor Outlet",
                "region": "Secondary market",
                "shop_domain": "harbor-outlet.myshopify.com",
                "connection_id": "shopify_eu",
            },
        ],
        simulate=True,
    ),
}

_tenant_db: Optional[TenantDatabase] = None


def _initialize_tenant_db() -> Optional[TenantDatabase]:
    database_url = configured_database_url()
    if not database_url:
        return None
    db = TenantDatabase(database_url)
    db.seed_missing_tenants(tenants.values())
    tenants.clear()
    tenants.update({record["id"]: runtime_from_record(record) for record in db.list_tenants()})
    logger.info("Loaded %s tenant runtime(s) from Postgres.", len(tenants))
    return db


_tenant_db = _initialize_tenant_db()


def tenant_persistence_enabled() -> bool:
    return _tenant_db is not None


def list_tenant_runtimes() -> List[Dict[str, Any]]:
    if _tenant_db:
        tenants.clear()
        tenants.update({record["id"]: runtime_from_record(record) for record in _tenant_db.list_tenants()})
    return list(tenants.values())


def get_tenant_runtime(tenant_id: str) -> Optional[Dict[str, Any]]:
    if _tenant_db:
        record = _tenant_db.get_tenant(tenant_id)
        if not record:
            tenants.pop(tenant_id, None)
            return None
        tenants[tenant_id] = runtime_from_record(record)
    return tenants.get(tenant_id)


def tenant_exists(tenant_id: str) -> bool:
    return get_tenant_runtime(tenant_id) is not None


def save_tenant_runtime(runtime: Dict[str, Any]) -> Dict[str, Any]:
    if _tenant_db:
        runtime = runtime_from_record(_tenant_db.create_tenant(runtime))
    tenants[runtime["id"]] = runtime
    return runtime


def persist_fivetran_group_id(runtime: Dict[str, Any]) -> None:
    if not _tenant_db:
        return
    group_id = (runtime.get("fivetran_group_id") or "").strip()
    if group_id:
        _tenant_db.update_fivetran_group_id(runtime["id"], group_id)


def persist_store_connection_id(runtime: Dict[str, Any], connection_id: str, fivetran_connection_id: str) -> None:
    for store in runtime.get("stores", []):
        if store.get("connection_id") == connection_id or store.get("fivetran_connection_id") == connection_id:
            store["fivetran_connection_id"] = fivetran_connection_id
            break
    if _tenant_db:
        _tenant_db.update_stores(runtime["id"], runtime.get("stores", []))
    tenants[runtime["id"]] = runtime


def delete_tenant_runtime(tenant_id: str) -> None:
    if _tenant_db:
        _tenant_db.delete_tenant(tenant_id)
    tenants.pop(tenant_id, None)


def owner_public_view(runtime: Dict[str, Any]) -> Dict[str, Any]:
    owner = runtime["owner"]
    return {
        "name": owner["name"],
        "email": owner["email"],
        "created_at": owner.get("created_at"),
    }


def tenant_public_view(runtime: Dict[str, Any]) -> Dict[str, Any]:
    stores = runtime.get("stores", [])
    return {
        "id": runtime["id"],
        "name": runtime["name"],
        "segment": runtime["segment"],
        "owner_name": runtime["owner"]["name"],
        "store_count": len(stores),
        "primary_store_id": stores[0]["id"] if stores else None,
        "created_at": runtime.get("created_at"),
        "simulate": runtime["simulate"],
        "has_credentials": bool(runtime["fivetran_api_key"] and runtime["fivetran_api_secret"]),
        "fivetran_group_id": runtime.get("fivetran_group_id"),
    }


def store_public_view(runtime: Dict[str, Any], store: Dict[str, str]) -> Dict[str, Any]:
    connection_id = store["connection_id"]
    if runtime["simulate"]:
        connection = runtime["simulator"].connections.get(connection_id, {})
        status = connection.get("status", {})
        return {
            "id": store["id"],
            "name": store["name"],
            "region": store.get("region") or "Primary market",
            "service": store.get("service") or "shopify",
            "shop_domain": store["shop_domain"],
            "connection_id": connection_id,
            "created_at": store.get("created_at"),
            "connection_status": status.get("setup_state", "NOT_CONNECTED"),
            "sync_status": status.get("sync_state", "UNKNOWN"),
            "schema_status": status.get("update_state", "UNKNOWN"),
            "last_synced_at": connection.get("succeeded_at"),
        }

    has_credentials = bool(runtime["fivetran_api_key"] and runtime["fivetran_api_secret"])
    connection_status = "CREDENTIALS_PROVIDED" if has_credentials else "NOT_CONFIGURED"
    public_store = {
        "id": store["id"],
        "name": store["name"],
        "region": store.get("region") or "Primary market",
        "service": store.get("service") or "shopify",
        "shop_domain": store["shop_domain"],
        "connection_id": connection_id,
        "created_at": store.get("created_at"),
        "connection_status": connection_status,
        "sync_status": "UNKNOWN",
        "schema_status": "UNKNOWN",
        "last_synced_at": None,
    }
    if store.get("fivetran_connection_id"):
        public_store["fivetran_connection_id"] = store["fivetran_connection_id"]
    return public_store


def find_store_by_connection_id(runtime: Dict[str, Any], connection_id: str) -> Optional[Dict[str, str]]:
    return next(
        (
            store
            for store in runtime["stores"]
            if store["connection_id"] == connection_id or store.get("fivetran_connection_id") == connection_id
        ),
        None,
    )


def resolve_tenant(tenant_id: Optional[str]) -> Dict[str, Any]:
    resolved_id = (tenant_id or DEFAULT_TENANT_ID).strip()
    runtime = get_tenant_runtime(resolved_id)
    if runtime is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "tenant_not_found",
                "message": f"Tenant '{resolved_id}' was not found.",
                "tenant_id": resolved_id,
            },
        )
    return runtime
