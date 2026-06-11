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
        trace_entry = {"tool": "list_connections", "arguments": {}, "status": "running"}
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
            trace_entry["status"] = "success"
            trace_entry["result"] = res
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    async def get_connection_details(connection_id: str) -> dict:
        """Get detailed status, setup tests, and configurations of a specific connection by its ID."""
        args = {"connection_id": connection_id}
        trace_entry = {"tool": "get_connection_details", "arguments": args, "status": "running"}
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
            trace_entry["status"] = "success"
            trace_entry["result"] = res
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
        trace_entry = {"tool": "modify_connection", "arguments": args, "status": "running"}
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
            trace_entry["status"] = "success"
            trace_entry["result"] = res
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    async def sync_connection(connection_id: str) -> dict:
        """Trigger an on-demand data sync run for a connection."""
        args = {"connection_id": connection_id}
        trace_entry = {"tool": "sync_connection", "arguments": args, "status": "running"}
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
            trace_entry["status"] = "success"
            trace_entry["result"] = res
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    async def get_connection_schema_config(connection_id: str) -> dict:
        """Get the schema and table configuration for a specific connection."""
        args = {"connection_id": connection_id}
        trace_entry = {"tool": "get_connection_schema_config", "arguments": args, "status": "running"}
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
            trace_entry["status"] = "success"
            trace_entry["result"] = res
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
        trace_entry = {"tool": "modify_connection_schema_config", "arguments": args, "status": "running"}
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
            trace_entry["status"] = "success"
            trace_entry["result"] = res
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    async def get_revenue_metrics() -> dict:
        """Get current net revenue, gross sales across storefronts, and payment refunds."""
        trace_entry = {"tool": "get_revenue_metrics", "arguments": {}, "status": "running"}
        trace.append(trace_entry)
        try:
            res = simulator.get_revenue_metrics()
            trace_entry["status"] = "success"
            trace_entry["result"] = res
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    async def get_return_rates() -> dict:
        """Get return rates and sizing feedback for e-commerce products."""
        trace_entry = {"tool": "get_return_rates", "arguments": {}, "status": "running"}
        trace.append(trace_entry)
        try:
            res = simulator.get_return_rates()
            trace_entry["status"] = "success"
            trace_entry["result"] = res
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

    system_instruction = (
        "You are Flonetic, a premium Virtual CFO and data flow co-pilot for e-commerce store owners.\n"
        f"You are currently operating inside the tenant workspace '{runtime['name']}' ({runtime['id']}).\n"
        "Never mix data, credentials, connection state, or recommendations across tenant workspaces.\n"
        "Your mission is to help merchants track their net revenue, manage returns, fix pipeline errors, and sync data.\n\n"
        "GUIDELINES:\n"
        "1. When the user asks about revenue or store performance, use the get_revenue_metrics tool first to check sales and net revenue. Explain if EU revenue is missing due to a sync failure.\n"
        "2. When the user asks about returns or refund cadence, use the get_return_rates tool to identify which products have sizing/stitching issues and high return rates.\n"
        "3. If shopify_eu is disconnected, explain that consolidated revenue metrics are stale and suggest connecting shopify_eu by modifying its shop domain config.\n"
        "4. If shopify_us warns about schema drift, explain which columns are disabled and ask to enable them. If the user agrees, enable them using modify_connection_schema_config.\n"
        "5. Speak in clear, friendly business/merchant terms, but stay capable of running the raw Fivetran tool chain behind the scenes."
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
