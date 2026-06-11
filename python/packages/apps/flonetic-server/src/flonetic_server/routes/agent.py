import json
import logging
import os
from typing import Any, Dict, Optional

from fastapi import APIRouter, Header, HTTPException
from google import genai
from google.genai import types

from flonetic_server.mcp_client import call_live_mcp_tool
from flonetic_server.routes.state import build_state_payload
from flonetic_server.schemas import ChatPayload
from flonetic_server.tenants import resolve_tenant


logger = logging.getLogger("flonetic.server")
router = APIRouter()


SENSITIVE_TRACE_KEYS = {
    "api_key",
    "api_secret",
    "access_token",
    "client_secret",
    "connect_card_token",
    "password",
    "refresh_token",
    "secret",
    "token",
}


def redact_trace_value(value: Any) -> Any:
    """Return a UI-safe copy of trace arguments/results without changing tool payloads."""
    if isinstance(value, dict):
        redacted = {}
        for key, item in value.items():
            if any(sensitive in key.lower() for sensitive in SENSITIVE_TRACE_KEYS):
                redacted[key] = "REDACTED"
            else:
                redacted[key] = redact_trace_value(item)
        return redacted
    if isinstance(value, list):
        return [redact_trace_value(item) for item in value]
    return value


def build_trace_entry(runtime: Dict[str, Any], tool: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "tool": tool,
        "arguments": redact_trace_value(arguments),
        "status": "running",
        "metadata": {
            "tenant_id": runtime.get("id"),
            "tenant_name": runtime.get("name"),
            "mode": "simulate" if runtime.get("simulate") else "live",
        },
    }


def complete_trace_entry(trace_entry: Dict[str, Any], result: Any) -> None:
    trace_entry["status"] = "success"
    trace_entry["result"] = redact_trace_value(result)


def build_tenant_prompt_context(runtime: Dict[str, Any]) -> Dict[str, Any]:
    stores = runtime.get("stores", [])
    service_allowlist = sorted(
        {
            connection.get("service")
            for connection in getattr(runtime.get("simulator"), "connections", {}).values()
            if connection.get("service")
        }
    )
    connection_ids = sorted(
        getattr(runtime.get("simulator"), "connections", {}).keys()
    )

    return {
        "id": runtime.get("id"),
        "name": runtime.get("name"),
        "segment": runtime.get("segment"),
        "mode": "simulate" if runtime.get("simulate") else "live",
        "owner": runtime.get("owner", {}),
        "stores": stores,
        "store_connection_ids": [store.get("connection_id") for store in stores],
        "runtime_connection_ids": connection_ids,
        "runtime_service_allowlist": service_allowlist,
        "square_runtime_available": "square" in service_allowlist,
    }


@router.post("/api/chat")
async def chat_with_agent(
    payload: ChatPayload,
    x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant"),
):
    """Process user chat, delegate tool execution to MCP / simulator, and return response + trace."""
    runtime = resolve_tenant(x_flonetic_tenant)
    simulator = runtime["simulator"]
    gemini_key = runtime["gemini_api_key"] or os.getenv("GEMINI_API_KEY", "")
    if not gemini_key:
        raise HTTPException(
            status_code=400,
            detail="Gemini API Key is missing. Please set it in the settings panel or environment.",
        )

    client = genai.Client(api_key=gemini_key)
    trace = []

    async def list_connections() -> dict:
        """List all Fivetran e-commerce connections along with their sync statuses."""
        trace_entry = build_trace_entry(runtime, "list_connections", {})
        trace.append(trace_entry)
        try:
            if runtime["simulate"]:
                res = simulator.list_connections()
            else:
                res = await call_live_mcp_tool(
                    runtime,
                    "list_connections",
                    {"schema_file": "open-api-definitions/connections/list_connections.json"},
                )
            complete_trace_entry(trace_entry, res)
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    async def get_connection_details(connection_id: str) -> dict:
        """Get detailed status, setup tests, and configurations of a specific connection by its ID."""
        args = {"connection_id": connection_id}
        trace_entry = build_trace_entry(runtime, "get_connection_details", args)
        trace.append(trace_entry)
        try:
            if runtime["simulate"]:
                res = simulator.get_connection_details(connection_id)
            else:
                res = await call_live_mcp_tool(
                    runtime,
                    "get_connection_details",
                    {
                        "schema_file": "open-api-definitions/connections/connection_details.json",
                        "connection_id": connection_id,
                    },
                )
            complete_trace_entry(trace_entry, res)
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    async def modify_connection(
        connection_id: str,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        paused: Optional[bool] = None,
        sync_frequency: Optional[int] = None,
        shop: Optional[str] = None,
    ) -> dict:
        """Update connection settings such as shopify shop domain name, paused state, or sync frequency."""
        args = {
            "connection_id": connection_id,
            "client_id": client_id,
            "client_secret": client_secret,
            "paused": paused,
            "sync_frequency": sync_frequency,
            "shop": shop,
        }
        trace_entry = build_trace_entry(runtime, "modify_connection", args)
        trace.append(trace_entry)
        try:
            body: Dict[str, Any] = {}
            config = {}
            if client_id:
                config["client_id"] = client_id
            if client_secret:
                config["client_secret"] = client_secret
            if shop:
                config["shop"] = shop

            if config:
                body["config"] = config
            if paused is not None:
                body["paused"] = paused
            if sync_frequency is not None:
                body["sync_frequency"] = sync_frequency

            if runtime["simulate"]:
                res = simulator.modify_connection(connection_id, body)
            else:
                res = await call_live_mcp_tool(
                    runtime,
                    "modify_connection",
                    {
                        "schema_file": "open-api-definitions/connections/modify_connection.json",
                        "connection_id": connection_id,
                        "request_body": json.dumps(body),
                    },
                )
            complete_trace_entry(trace_entry, res)
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    async def sync_connection(connection_id: str) -> dict:
        """Trigger an on-demand data sync run for a connection."""
        args = {"connection_id": connection_id}
        trace_entry = build_trace_entry(runtime, "sync_connection", args)
        trace.append(trace_entry)
        try:
            if runtime["simulate"]:
                res = simulator.sync_connection(connection_id)
            else:
                res = await call_live_mcp_tool(
                    runtime,
                    "sync_connection",
                    {
                        "schema_file": "open-api-definitions/connections/sync_connection.json",
                        "connection_id": connection_id,
                        "request_body": "{}",
                    },
                )
            complete_trace_entry(trace_entry, res)
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    async def get_connection_schema_config(connection_id: str) -> dict:
        """Get the schema and table configuration for a specific connection."""
        args = {"connection_id": connection_id}
        trace_entry = build_trace_entry(runtime, "get_connection_schema_config", args)
        trace.append(trace_entry)
        try:
            if runtime["simulate"]:
                res = simulator.get_connection_schema_config(connection_id)
            else:
                res = await call_live_mcp_tool(
                    runtime,
                    "get_connection_schema_config",
                    {
                        "schema_file": "open-api-definitions/connections/connection_schema_config.json",
                        "connection_id": connection_id,
                    },
                )
            complete_trace_entry(trace_entry, res)
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    async def modify_connection_schema_config(
        connection_id: str,
        schema_name: str,
        table_name: str,
        column_name: str,
        enabled: bool,
    ) -> dict:
        """Enable or disable sync for a specific column in a connection schema."""
        args = {
            "connection_id": connection_id,
            "schema_name": schema_name,
            "table_name": table_name,
            "column_name": column_name,
            "enabled": enabled,
        }
        trace_entry = build_trace_entry(runtime, "modify_connection_schema_config", args)
        trace.append(trace_entry)
        try:
            body = {
                schema_name: {
                    "tables": {
                        table_name: {
                            "columns": {
                                column_name: {
                                    "enabled": enabled,
                                }
                            }
                        }
                    }
                }
            }

            if runtime["simulate"]:
                res = simulator.modify_connection_schema_config(connection_id, body)
            else:
                res = await call_live_mcp_tool(
                    runtime,
                    "modify_connection_schema_config",
                    {
                        "schema_file": "open-api-definitions/connections/modify_connection_schema_config.json",
                        "connection_id": connection_id,
                        "request_body": json.dumps(body),
                    },
                )
            complete_trace_entry(trace_entry, res)
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    async def get_revenue_metrics() -> dict:
        """Get current net revenue, gross sales across storefronts, and payment refunds."""
        trace_entry = build_trace_entry(runtime, "get_revenue_metrics", {})
        trace.append(trace_entry)
        try:
            res = simulator.get_revenue_metrics()
            complete_trace_entry(trace_entry, res)
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    async def get_return_rates() -> dict:
        """Get return rates and sizing feedback for e-commerce products."""
        trace_entry = build_trace_entry(runtime, "get_return_rates", {})
        trace.append(trace_entry)
        try:
            res = simulator.get_return_rates()
            complete_trace_entry(trace_entry, res)
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    tools_list = [
        list_connections,
        get_connection_details,
        modify_connection,
        sync_connection,
        get_connection_schema_config,
        modify_connection_schema_config,
        get_revenue_metrics,
        get_return_rates,
    ]

    contents = []
    for msg in payload.history:
        contents.append(
            types.Content(
                role="user" if msg.role == "user" else "model",
                parts=[types.Part.from_text(text=msg.content)],
            )
        )
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=payload.message)]))

    tenant_context = build_tenant_prompt_context(runtime)
    tenant_context_json = json.dumps(tenant_context, indent=2, sort_keys=True)
    square_guardrail = (
        "Square is available in this tenant runtime."
        if tenant_context["square_runtime_available"]
        else "Square is not exposed by this tenant runtime. Do not claim Square is connected, syncing, "
        "broken, repaired, or part of revenue unless a tool result in this conversation explicitly shows "
        "a connection whose service is 'square'."
    )

    system_instruction = (
        "You are Flonetic, a premium Virtual CFO and data flow co-pilot for e-commerce store owners.\n"
        "You run the Flowgent Gemini Agent implementation for this tenant only.\n"
        "Structured tenant context from runtime:\n"
        f"{tenant_context_json}\n\n"
        "Never mix data, credentials, connection state, or recommendations across tenant workspaces.\n"
        "Do not reveal credentials, tokens, API secrets, or raw secret values.\n"
        f"{square_guardrail}\n\n"
        "Mission: help merchants track net revenue, understand returns, repair data pipelines, and sync data "
        "using the available Fivetran and business metric tools.\n\n"
        "Tool sequencing and operating rules:\n"
        "1. For revenue drops, missing revenue, stale revenue, or store performance questions, call "
        "get_revenue_metrics first. Then call list_connections to verify connector state before diagnosing "
        "the cause. If a storefront revenue source is zero or stale, inspect the failed or paused Shopify "
        "connection returned by list_connections with get_connection_details before suggesting repair.\n"
        "2. For missing storefront revenue, treat a failed or paused storefront connection as the likely "
        "blocker. Explain that consolidated revenue is stale or incomplete until that storefront reconnects. "
        "If the user explicitly asks you to repair, reconnect, fix, or proceed, use modify_connection with "
        "the known shop domain from tenant context when available, then trigger sync_connection only after "
        "the connection reports as connected or the modify call succeeds. If sync fails, report the tool "
        "message.\n"
        "3. For return-rate or refund-cadence concerns, call get_return_rates first and identify products "
        "with high return ratios and reasons. When the concern involves sizing feedback, schema drift, or "
        "missing customer attributes, inspect the relevant Shopify connection schema with "
        "get_connection_schema_config before recommending a schema change.\n"
        "4. For schema drift or disabled-column warnings, first call list_connections or "
        "get_connection_details to verify the warning, then call get_connection_schema_config. Name the "
        "disabled columns and ask for confirmation before enabling them unless the user has already asked "
        "you to enable or fix them. When approved, use modify_connection_schema_config for only the needed "
        "columns, then summarize the updated status.\n"
        "5. For sync and repair flows, verify current connection status before modifying anything. Do not "
        "trigger sync on a failed connection until credentials or configuration have been repaired. Do not "
        "pause, unpause, change frequency, or modify config unless the user requested that operation or gave "
        "clear approval.\n"
        "6. If a tool result conflicts with the tenant context, trust the latest tool result for this turn and "
        "explain the observed state. If a needed runtime detail is unavailable, say what is missing and use "
        "the safest next tool to verify it.\n"
        "7. Speak in clear merchant terms. Include concise numbers from tool results, the likely business "
        "impact, and the next operational step. Avoid unsupported platform claims."
    )

    try:
        logger.info("Sending e-commerce chat request to Gemini...")
        response = await client.aio.models.generate_content(
            model="gemini-2.5-flash",
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                tools=tools_list,
                temperature=0.1,
            ),
        )

        agent_text = response.text or ""
        logger.info(f"Gemini output: {agent_text}")

        return {
            "response": agent_text,
            "trace": trace,
            "state": await build_state_payload(runtime),
        }
    except Exception as e:
        logger.error(f"Error in Gemini chat: {e}")
        raise HTTPException(status_code=500, detail=f"Gemini CFO Error: {str(e)}")
