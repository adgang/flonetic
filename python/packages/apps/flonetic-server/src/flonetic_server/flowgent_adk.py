import os
from typing import Any, Dict

from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.tools import ToolContext
from google.genai import types

from flonetic_server.mcp_client import call_live_mcp_tool
from flonetic_server.routes.state import build_state_payload
from flonetic_server.tenants import resolve_tenant


FLOWGENT_INSTRUCTION = """
You are Flowgent, a data flow agent for e-commerce operators.

Operate inside one tenant workspace at a time. Help the operator understand revenue,
returns, connector health, sync state, and data repair options. Prefer verified tool
results over assumptions, never expose secrets, and ask for confirmation before taking
actions that modify live connector state.

Use tools before diagnosing connector health, revenue gaps, schema warnings, or return
patterns. If the session does not specify a tenant, use the default workspace. In live
mode, only report connector state returned by tools; do not infer that a source is
connected from configured credentials alone.
""".strip()


def _runtime_from_context(tool_context: ToolContext) -> Dict[str, Any]:
    tenant_id = str(tool_context.state.get("tenant_id") or "").strip() or None
    return resolve_tenant(tenant_id)


async def get_workspace_state(tool_context: ToolContext) -> dict:
    """Get the current tenant workspace, mode, connectors, logs, and metric summary."""
    runtime = _runtime_from_context(tool_context)
    return await build_state_payload(runtime)


async def list_data_connections(tool_context: ToolContext) -> dict:
    """List the tenant's data source connections and their setup and sync status."""
    runtime = _runtime_from_context(tool_context)
    if runtime["simulate"]:
        return {"status": "success", "data": {"items": list(runtime["simulator"].connections.values())}}

    return await call_live_mcp_tool(
        runtime,
        "list_connections",
        {"schema_file": "open-api-definitions/connections/list_connections.json"},
    )


async def get_data_connection_details(connection_id: str, tool_context: ToolContext) -> dict:
    """Get detailed status, setup tests, and configuration for one connection id."""
    runtime = _runtime_from_context(tool_context)
    if runtime["simulate"]:
        return runtime["simulator"].get_connection_details(connection_id)

    return await call_live_mcp_tool(
        runtime,
        "get_connection_details",
        {
            "schema_file": "open-api-definitions/connections/connection_details.json",
            "connection_id": connection_id,
        },
    )


async def get_data_connection_schema(connection_id: str, tool_context: ToolContext) -> dict:
    """Get schema, table, and column sync configuration for one connection id."""
    runtime = _runtime_from_context(tool_context)
    if runtime["simulate"]:
        return runtime["simulator"].get_connection_schema_config(connection_id)

    return await call_live_mcp_tool(
        runtime,
        "get_connection_schema_config",
        {
            "schema_file": "open-api-definitions/connections/connection_schema_config.json",
            "connection_id": connection_id,
        },
    )


async def get_revenue_metrics(tool_context: ToolContext) -> dict:
    """Get tenant revenue metrics including storefront sales, refunds, and net revenue."""
    runtime = _runtime_from_context(tool_context)
    if not runtime["simulate"]:
        return {
            "status": "unavailable",
            "message": "Revenue metrics are not computed for live mode yet. Inspect connector sync state instead.",
        }
    return {"status": "success", "data": runtime["simulator"].get_revenue_metrics()}


async def get_return_rates(tool_context: ToolContext) -> dict:
    """Get product return rates, return cadence, and dominant return reasons."""
    runtime = _runtime_from_context(tool_context)
    if not runtime["simulate"]:
        return {
            "status": "unavailable",
            "message": "Return-rate metrics are not computed for live mode yet. Inspect connector sync state instead.",
        }
    return {"status": "success", "data": runtime["simulator"].get_return_rates()}


root_agent = Agent(
    name="flowgent",
    model=Gemini(
        model=os.getenv("FLOWGENT_ADK_MODEL", "gemini-2.5-flash"),
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=FLOWGENT_INSTRUCTION,
    description="Tenant-scoped data flow agent for connector health, revenue, returns, and schema inspection.",
    tools=[
        get_workspace_state,
        list_data_connections,
        get_data_connection_details,
        get_data_connection_schema,
        get_revenue_metrics,
        get_return_rates,
    ],
)

app = App(
    root_agent=root_agent,
    name="app",
)
