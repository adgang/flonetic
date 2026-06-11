import json
import logging
from typing import Any, Dict

from flonetic_server.mcp_client import call_live_mcp_tool
from flonetic_server.tenants import persist_fivetran_group_id


logger = logging.getLogger("flonetic.server")


def tenant_group_name(runtime: Dict[str, Any]) -> str:
    table_id = runtime.get("table_id")
    if isinstance(table_id, int):
        return f"tenant_{table_id}"
    return f"tenant_{runtime['id']}"


def _extract_group_id(response: dict) -> str | None:
    data = response.get("data", {})
    if isinstance(data, dict):
        group_id = data.get("id")
        if isinstance(group_id, str) and group_id.strip():
            return group_id.strip()
    return None


async def ensure_tenant_group(runtime: Dict[str, Any]) -> str:
    existing_group_id = (runtime.get("fivetran_group_id") or "").strip()
    if existing_group_id:
        return existing_group_id

    group_name = tenant_group_name(runtime)
    groups_res = await call_live_mcp_tool(
        runtime,
        "list_groups",
        {"schema_file": "open-api-definitions/groups/list_all_groups.json"},
    )
    for group in groups_res.get("data", {}).get("items", []):
        if group.get("name") == group_name and group.get("id"):
            runtime["fivetran_group_id"] = group["id"]
            persist_fivetran_group_id(runtime)
            logger.info("Using existing Fivetran group '%s' for tenant '%s'.", group["id"], runtime["id"])
            return group["id"]

    create_res = await call_live_mcp_tool(
        runtime,
        "create_group",
        {
            "schema_file": "open-api-definitions/groups/create_group.json",
            "request_body": json.dumps({"name": group_name}),
        },
    )
    created_group_id = _extract_group_id(create_res)
    if not created_group_id:
        raise RuntimeError(f"Fivetran group creation did not return a group id for tenant '{runtime['id']}'.")

    runtime["fivetran_group_id"] = created_group_id
    persist_fivetran_group_id(runtime)
    logger.info("Created Fivetran group '%s' for tenant '%s'.", created_group_id, runtime["id"])
    return created_group_id
