from typing import Optional

from fastapi import APIRouter, Header, HTTPException

from flonetic_server.fivetran_groups import ensure_tenant_group
from flonetic_server.mcp_client import FivetranMCPError
from flonetic_server.schemas import SignupPayload
from flonetic_server.tenants import (
    create_tenant_runtime,
    delete_tenant_runtime,
    get_tenant_runtime,
    list_tenant_runtimes,
    owner_public_view,
    resolve_tenant,
    save_tenant_runtime,
    store_public_view,
    tenant_persistence_enabled,
    tenant_exists,
    tenant_public_view,
)


router = APIRouter()


def _slugify(value: str, fallback: str) -> str:
    slug = "".join(char.lower() if char.isalnum() else "-" for char in value).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug or fallback


def _build_owner_session(runtime: dict, *, created: bool = False) -> dict:
    return {
        "owner": owner_public_view(runtime),
        "tenant": tenant_public_view(runtime),
        "stores": [store_public_view(runtime, store) for store in runtime["stores"]],
        "session": {
            "tenant_id": runtime["id"],
            "created": created,
        },
    }


def _find_existing_owner_workspace(payload: SignupPayload) -> Optional[dict]:
    for runtime in list_tenant_runtimes():
        if runtime["owner"]["email"] != payload.owner_email:
            continue
        if any(store["shop_domain"] == payload.shop_domain for store in runtime["stores"]):
            return runtime
    return None


def _next_available_tenant_id(base_id: str) -> str:
    tenant_id = base_id
    suffix = 2
    while tenant_exists(tenant_id):
        tenant_id = f"{base_id}-{suffix}"
        suffix += 1
    return tenant_id


def _connection_id_for_tenant(tenant_id: str) -> str:
    safe_tenant_id = tenant_id.replace("-", "_")
    return f"shopify_{safe_tenant_id}"


@router.get("/api/tenants")
async def list_tenants():
    """List available tenant workspaces."""
    return {"tenants": [tenant_public_view(runtime) for runtime in list_tenant_runtimes()]}


@router.post("/api/signup")
async def signup_owner(payload: SignupPayload):
    """Create or select an owner workspace."""
    if payload.tenant_id:
        runtime = get_tenant_runtime(payload.tenant_id)
        if runtime:
            if runtime["owner"]["email"] != payload.owner_email:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "tenant_owner_mismatch",
                        "message": "That tenant is already associated with a different owner email.",
                        "tenant_id": payload.tenant_id,
                    },
                )
            return _build_owner_session(runtime, created=False)

    existing_runtime = _find_existing_owner_workspace(payload)
    if existing_runtime:
        return _build_owner_session(existing_runtime, created=False)

    base_id = payload.tenant_id or _slugify(payload.business_name, "merchant")
    tenant_id = base_id if payload.tenant_id else _next_available_tenant_id(base_id)
    if tenant_exists(tenant_id):
        runtime = get_tenant_runtime(tenant_id)
        if runtime["owner"]["email"] != payload.owner_email:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "tenant_owner_mismatch",
                    "message": "That tenant is already associated with a different owner email.",
                    "tenant_id": payload.tenant_id,
                },
            )
        raise HTTPException(
            status_code=409,
            detail={
                "code": "tenant_id_unavailable",
                "message": "That tenant_id is already in use.",
                "tenant_id": tenant_id,
            },
        )

    runtime = create_tenant_runtime(
        tenant_id,
        payload.business_name,
        "Shopify merchant",
        payload.owner_name,
        payload.owner_email,
        [
            {
                "id": f"{tenant_id}-primary",
                "name": payload.store_name or payload.business_name,
                "region": payload.store_region or "Primary market",
                "service": "shopify",
                "shop_domain": payload.shop_domain,
                "connection_id": _connection_id_for_tenant(tenant_id),
            },
        ],
    )
    persisted_before_group = False
    if tenant_persistence_enabled():
        runtime = save_tenant_runtime(runtime)
        persisted_before_group = True

    if not runtime["simulate"]:
        try:
            await ensure_tenant_group(runtime)
        except FivetranMCPError as e:
            if persisted_before_group:
                delete_tenant_runtime(tenant_id)
            raise HTTPException(
                status_code=502,
                detail={
                    "code": "fivetran_group_creation_failed",
                    "message": str(e),
                    "tenant_id": tenant_id,
                },
            ) from e
        except Exception as e:
            if persisted_before_group:
                delete_tenant_runtime(tenant_id)
            raise HTTPException(
                status_code=502,
                detail={
                    "code": "fivetran_group_creation_failed",
                    "message": f"Could not create Fivetran group for tenant '{tenant_id}': {e}",
                    "tenant_id": tenant_id,
                },
            ) from e
    if not persisted_before_group:
        runtime = save_tenant_runtime(runtime)

    return _build_owner_session(runtime, created=True)


@router.get("/api/me")
async def get_current_owner(x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant")):
    """Return the selected store owner workspace."""
    runtime = resolve_tenant(x_flonetic_tenant)
    return _build_owner_session(runtime)
