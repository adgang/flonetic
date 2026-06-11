import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Header

from flonetic_server.mcp_client import call_live_mcp_tool
from flonetic_server.schemas import ModePayload
from flonetic_server.tenants import resolve_tenant, tenant_public_view


logger = logging.getLogger("flonetic.server")
router = APIRouter()


async def build_state_payload(runtime: Dict[str, Any]) -> Dict[str, Any]:
    simulator = runtime["simulator"]

    if runtime["simulate"]:
        connections = list(simulator.connections.values())
        logs = simulator.get_logs()
        kpis = {
            "revenue": simulator.get_revenue_metrics(),
            "returns": simulator.get_return_rates(),
        }
    else:
        try:
            res = await call_live_mcp_tool(
                runtime,
                "list_connections",
                {"schema_file": "open-api-definitions/connections/list_connections.json"},
            )
            connections = res.get("data", {}).get("items", [])
            logs = [
                {
                    "timestamp": c.get("succeeded_at") or c.get("failed_at") or "",
                    "connector_id": c.get("id"),
                    "message": f"Connection service: {c.get('service')}. Setup status: {c.get('status', {}).get('setup_state')}",
                }
                for c in connections
            ]
            kpis = {
                "revenue": {
                    "shopify_us_sales": 0,
                    "shopify_eu_sales": 0,
                    "stripe_refunds": 0,
                    "net_revenue": 0,
                    "is_eu_syncing": False,
                },
                "returns": {},
            }
        except Exception as e:
            logger.error(f"Error fetching live Fivetran connections: {e}")
            connections = []
            logs = [{"timestamp": "", "connector_id": "error", "message": f"Failed to fetch live connections: {str(e)}"}]
            kpis = {"revenue": {}, "returns": {}}

    return {
        "tenant": tenant_public_view(runtime),
        "simulate": runtime["simulate"],
        "has_credentials": bool(runtime["fivetran_api_key"] and runtime["fivetran_api_secret"]),
        "connections": connections,
        "logs": logs,
        "kpis": kpis,
        "quickstart_models": simulator.quickstart_models if runtime["simulate"] else {},
    }


@router.get("/api/state")
async def get_state(x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant")):
    """Retrieve current connections, mode, activity logs, and business KPIs."""
    runtime = resolve_tenant(x_flonetic_tenant)
    return await build_state_payload(runtime)


@router.post("/api/mode")
async def toggle_mode(
    payload: ModePayload,
    x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant"),
):
    """Toggle between simulation and live modes and update credentials."""
    runtime = resolve_tenant(x_flonetic_tenant)
    runtime["simulate"] = payload.simulate

    if payload.fivetran_api_key is not None:
        runtime["fivetran_api_key"] = payload.fivetran_api_key
    if payload.fivetran_api_secret is not None:
        runtime["fivetran_api_secret"] = payload.fivetran_api_secret
    if payload.gemini_api_key is not None:
        runtime["gemini_api_key"] = payload.gemini_api_key

    logger.info(f"Mode updated for tenant {runtime['id']}: Simulate={runtime['simulate']}")
    return {"status": "ok", "tenant": tenant_public_view(runtime), "simulate": runtime["simulate"]}
