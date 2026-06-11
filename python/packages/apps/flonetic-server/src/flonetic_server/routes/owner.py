from typing import Optional

from fastapi import APIRouter, Header

from flonetic_server.schemas import SignupPayload
from flonetic_server.tenants import (
    create_tenant_runtime,
    resolve_tenant,
    store_public_view,
    tenant_public_view,
    tenants,
)


router = APIRouter()


@router.get("/api/tenants")
async def list_tenants():
    """List available tenant workspaces for the demo UI."""
    return {"tenants": [tenant_public_view(runtime) for runtime in tenants.values()]}


@router.post("/api/signup")
async def signup_owner(payload: SignupPayload):
    """Create a demo tenant workspace for a newly signed-up store owner."""
    base_id = "".join(
        char.lower() if char.isalnum() else "-"
        for char in payload.business_name.strip()
    ).strip("-") or "merchant"
    tenant_id = base_id
    suffix = 2
    while tenant_id in tenants:
        tenant_id = f"{base_id}-{suffix}"
        suffix += 1

    shop_domain = payload.shop_domain.strip().replace("https://", "").replace("http://", "").strip("/")
    runtime = create_tenant_runtime(
        tenant_id,
        payload.business_name.strip(),
        "New Shopify merchant",
        payload.owner_name.strip(),
        payload.owner_email.strip(),
        [
            {
                "id": f"{tenant_id}-shopify",
                "name": payload.business_name.strip(),
                "region": "Primary market",
                "shop_domain": shop_domain,
                "connection_id": "shopify_us",
            },
        ],
    )
    tenants[tenant_id] = runtime

    return {
        "owner": runtime["owner"],
        "tenant": tenant_public_view(runtime),
        "stores": [store_public_view(runtime, store) for store in runtime["stores"]],
    }


@router.get("/api/me")
async def get_current_owner(x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant")):
    """Return the simulated signed-in store owner and their Shopify stores."""
    runtime = resolve_tenant(x_flonetic_tenant)
    return {
        "owner": runtime["owner"],
        "tenant": tenant_public_view(runtime),
        "stores": [store_public_view(runtime, store) for store in runtime["stores"]],
    }
