import os
from typing import Any, Dict

from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.tools import ToolContext
from google.genai import types

from flonetic_server.mcp_client import call_live_mcp_tool
from flonetic_server.routes.state import build_state_payload
from flonetic_server.tenants import find_store_by_connection_id, resolve_tenant, store_public_view


FLOWGENT_INSTRUCTION = """
You are Flowgent, a data flow agent for e-commerce operators.

Operate inside one tenant workspace at a time. Help the operator understand revenue,
returns, connector health, sync state, and data repair options. Prefer verified tool
results over assumptions, never expose secrets, and ask for confirmation before taking
actions that modify live connector state.

Use tools before answering questions about the current workspace, store names,
store domains, connector health, revenue gaps, schema warnings, or return patterns.
For store identity questions, call get_storefront_sources. If the session does not
specify a tenant, use the default workspace. In live mode, only report connector
state returned by tools; do not infer that a source is connected from configured
credentials alone.
""".strip()


def _runtime_from_context(tool_context: ToolContext) -> Dict[str, Any]:
    tenant_id = str(tool_context.state.get("tenant_id") or "").strip() or None
    return resolve_tenant(tenant_id)


def _status_summary(connection: dict | None) -> dict:
    if not connection:
        return {
            "setup_state": "NOT_CONFIGURED",
            "sync_state": "UNKNOWN",
            "update_state": "UNKNOWN",
            "is_ready": False,
            "has_failures": False,
        }
    status = connection.get("status", {}) if isinstance(connection.get("status"), dict) else {}
    setup_state = status.get("setup_state", "UNKNOWN")
    sync_state = status.get("sync_state", "UNKNOWN")
    update_state = status.get("update_state", "UNKNOWN")
    return {
        "setup_state": setup_state,
        "sync_state": sync_state,
        "update_state": update_state,
        "paused": connection.get("paused"),
        "last_synced_at": connection.get("succeeded_at"),
        "failed_at": connection.get("failed_at"),
        "is_ready": setup_state == "CONNECTED" and sync_state not in {"PAUSED", "FAILED"},
        "has_failures": setup_state == "FAILED" or sync_state == "FAILED" or update_state == "FAILED",
        "has_warnings": update_state == "WARNING",
    }


def _failed_setup_tests(connection: dict | None) -> list[dict]:
    if not connection:
        return []
    status = connection.get("status", {}) if isinstance(connection.get("status"), dict) else {}
    tests = status.get("setup_tests", [])
    if not isinstance(tests, list):
        return []
    return [
        {
            "name": test.get("name"),
            "status": test.get("status"),
            "message": test.get("message"),
        }
        for test in tests
        if isinstance(test, dict) and test.get("status") != "SUCCESS"
    ]


def _disabled_schema_columns(schema_response: dict) -> list[dict]:
    data = schema_response.get("data", {})
    if not isinstance(data, dict):
        return []

    disabled_columns = []
    for schema_name, schema_config in data.items():
        if not isinstance(schema_config, dict):
            continue
        tables = schema_config.get("tables", {})
        if not isinstance(tables, dict):
            continue
        for table_name, table_config in tables.items():
            if not isinstance(table_config, dict):
                continue
            columns = table_config.get("columns", {})
            if not isinstance(columns, dict):
                continue
            for column_name, column_config in columns.items():
                if isinstance(column_config, dict) and column_config.get("enabled") is False:
                    disabled_columns.append(
                        {
                            "schema": schema_name,
                            "table": table_name,
                            "column": column_name,
                            "description": column_config.get("description"),
                        }
                    )
    return disabled_columns


def _resolved_source_id(runtime: dict, connection_id: str) -> tuple[dict | None, str]:
    store = find_store_by_connection_id(runtime, connection_id)
    resolved_connection_id = (
        (store or {}).get("fivetran_connection_id")
        or (store or {}).get("connection_id")
        or connection_id
    )
    return store, resolved_connection_id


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


async def get_storefront_sources(tool_context: ToolContext) -> dict:
    """List tenant stores with their configured data source ids and known setup state."""
    runtime = _runtime_from_context(tool_context)
    return {
        "status": "success",
        "tenant": {"id": runtime["id"], "name": runtime["name"], "simulate": runtime["simulate"]},
        "data": {"items": [store_public_view(runtime, store) for store in runtime.get("stores", [])]},
    }


async def get_data_connection_details(connection_id: str, tool_context: ToolContext) -> dict:
    """Get detailed status, setup tests, and configuration for one connection id."""
    runtime = _runtime_from_context(tool_context)
    _, resolved_connection_id = _resolved_source_id(runtime, connection_id)
    if runtime["simulate"]:
        return runtime["simulator"].get_connection_details(resolved_connection_id)

    return await call_live_mcp_tool(
        runtime,
        "get_connection_details",
        {
            "schema_file": "open-api-definitions/connections/connection_details.json",
            "connection_id": resolved_connection_id,
        },
    )


async def get_source_status(connection_id: str, tool_context: ToolContext) -> dict:
    """Get a concise tenant-safe status summary for one source connection."""
    runtime = _runtime_from_context(tool_context)
    store, resolved_connection_id = _resolved_source_id(runtime, connection_id)

    if runtime["simulate"]:
        connection = runtime["simulator"].connections.get(resolved_connection_id)
        return {
            "status": "success" if connection else "not_found",
            "tenant_id": runtime["id"],
            "connection_id": connection_id,
            "resolved_connection_id": resolved_connection_id,
            "store": store_public_view(runtime, store) if store else None,
            "source_status": _status_summary(connection),
            "failed_setup_tests": _failed_setup_tests(connection),
        }

    if not (store and store.get("fivetran_connection_id")):
        return {
            "status": "not_configured",
            "tenant_id": runtime["id"],
            "connection_id": connection_id,
            "store": store_public_view(runtime, store) if store else None,
            "source_status": _status_summary(None),
            "message": "No live source id has been created for this store yet.",
        }

    response = await call_live_mcp_tool(
        runtime,
        "get_connection_details",
        {
            "schema_file": "open-api-definitions/connections/connection_details.json",
            "connection_id": resolved_connection_id,
        },
    )
    connection = response.get("data") if isinstance(response.get("data"), dict) else None
    return {
        "status": "success",
        "tenant_id": runtime["id"],
        "connection_id": connection_id,
        "resolved_connection_id": resolved_connection_id,
        "store": store_public_view(runtime, store) if store else None,
        "source_status": _status_summary(connection),
        "failed_setup_tests": _failed_setup_tests(connection),
        "service": connection.get("service") if connection else None,
        "schema": connection.get("schema") if connection else None,
    }


async def get_data_connection_schema(connection_id: str, tool_context: ToolContext) -> dict:
    """Get schema, table, and column sync configuration for one connection id."""
    runtime = _runtime_from_context(tool_context)
    _, resolved_connection_id = _resolved_source_id(runtime, connection_id)
    if runtime["simulate"]:
        return runtime["simulator"].get_connection_schema_config(resolved_connection_id)

    return await call_live_mcp_tool(
        runtime,
        "get_connection_schema_config",
        {
            "schema_file": "open-api-definitions/connections/connection_schema_config.json",
            "connection_id": resolved_connection_id,
        },
    )


async def inspect_schema_drift(connection_id: str, tool_context: ToolContext) -> dict:
    """Inspect schema config for disabled columns that may explain missing data."""
    schema_response = await get_data_connection_schema(connection_id, tool_context)
    disabled_columns = _disabled_schema_columns(schema_response)
    return {
        "status": "success",
        "connection_id": connection_id,
        "disabled_column_count": len(disabled_columns),
        "disabled_columns": disabled_columns,
        "needs_review": bool(disabled_columns),
    }


async def diagnose_pipeline(connection_id: str, tool_context: ToolContext) -> dict:
    """Diagnose one source using setup, sync, schema, and recent activity evidence."""
    runtime = _runtime_from_context(tool_context)
    source_status = await get_source_status(connection_id, tool_context)
    schema_drift = await inspect_schema_drift(connection_id, tool_context)
    source = source_status.get("source_status", {})
    issues = []
    next_steps = []

    if source_status.get("status") in {"not_found", "not_configured"}:
        issues.append(source_status.get("message") or "Source is not configured for this tenant.")
        next_steps.append("Set up the source before checking sync health.")
    if source.get("has_failures"):
        for failed_test in source_status.get("failed_setup_tests", []):
            issues.append(f"{failed_test.get('name')}: {failed_test.get('message')}")
        next_steps.append("Open source setup and repair the failed authorization or setup test.")
    if source.get("has_warnings"):
        issues.append("Schema configuration has warnings.")
        next_steps.append("Inspect schema drift before changing selected columns.")
    if schema_drift["needs_review"]:
        issues.append(f"{schema_drift['disabled_column_count']} disabled schema columns need review.")
        next_steps.append("Confirm any schema-column changes before enabling them.")

    logs = []
    if runtime["simulate"]:
        logs = [
            log
            for log in runtime["simulator"].get_logs()
            if log.get("connector_id") in {connection_id, source_status.get("resolved_connection_id")}
        ][:5]

    return {
        "status": "success",
        "tenant_id": runtime["id"],
        "connection_id": connection_id,
        "summary": "No active issues found." if not issues else "Issues found; review evidence and next steps.",
        "issues": issues,
        "next_steps": list(dict.fromkeys(next_steps)),
        "source_status": source_status,
        "schema_drift": schema_drift,
        "recent_logs": logs,
    }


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
        get_storefront_sources,
        get_data_connection_details,
        get_source_status,
        get_data_connection_schema,
        inspect_schema_drift,
        diagnose_pipeline,
        get_revenue_metrics,
        get_return_rates,
    ],
)

app = App(
    root_agent=root_agent,
    name="app",
)
