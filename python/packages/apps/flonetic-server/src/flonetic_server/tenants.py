import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from flonetic_server.simulator import FivetranSimulator


DEFAULT_TENANT_ID = "northstar"


def create_tenant_runtime(
    tenant_id: str,
    name: str,
    segment: str,
    owner_name: str,
    owner_email: str,
    stores: List[Dict[str, str]],
    simulate: Optional[bool] = None,
    fivetran_group_id: Optional[str] = None,
) -> Dict[str, Any]:
    has_live_credentials = bool(os.getenv("FIVETRAN_API_KEY") and os.getenv("FIVETRAN_API_SECRET"))
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    normalized_stores = [
        {
            "id": store["id"],
            "name": store["name"],
            "region": store.get("region") or "Primary market",
            "service": store.get("service") or "shopify",
            "shop_domain": store["shop_domain"],
            "connection_id": store["connection_id"],
            "created_at": store.get("created_at") or now,
        }
        for store in stores
    ]
    return {
        "id": tenant_id,
        "name": name,
        "segment": segment,
        "created_at": now,
        "owner": {
            "name": owner_name,
            "email": owner_email,
            "created_at": now,
        },
        "stores": normalized_stores,
        "simulate": not has_live_credentials if simulate is None else simulate,
        "fivetran_api_key": os.getenv("FIVETRAN_API_KEY", ""),
        "fivetran_api_secret": os.getenv("FIVETRAN_API_SECRET", ""),
        "fivetran_group_id": fivetran_group_id,
        "gemini_api_key": os.getenv("GEMINI_API_KEY", ""),
        "simulator": FivetranSimulator(tenant_id=tenant_id, tenant_name=name),
    }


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
    return {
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


def find_store_by_connection_id(runtime: Dict[str, Any], connection_id: str) -> Optional[Dict[str, str]]:
    return next(
        (store for store in runtime["stores"] if store["connection_id"] == connection_id),
        None,
    )


def resolve_tenant(tenant_id: Optional[str]) -> Dict[str, Any]:
    resolved_id = (tenant_id or DEFAULT_TENANT_ID).strip()
    if resolved_id not in tenants:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "tenant_not_found",
                "message": f"Tenant '{resolved_id}' was not found.",
                "tenant_id": resolved_id,
            },
        )
    return tenants[resolved_id]
