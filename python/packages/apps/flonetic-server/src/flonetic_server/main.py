import os
import json
import logging
import asyncio
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

from google import genai
from google.genai import types

from flonetic_server.simulator import FivetranSimulator

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("flonetic.server")

app = FastAPI(title="Flonetic Agent Server")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

simulator = FivetranSimulator()
state = {
    "simulate": True,
    "fivetran_api_key": os.getenv("FIVETRAN_API_KEY", ""),
    "fivetran_api_secret": os.getenv("FIVETRAN_API_SECRET", ""),
    "gemini_api_key": os.getenv("GEMINI_API_KEY", ""),
}

async def call_live_mcp_tool(tool_name: str, arguments: dict) -> dict:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    if not state["fivetran_api_key"] or not state["fivetran_api_secret"]:
        raise ValueError("Live Fivetran API credentials are missing. Set them in Settings.")

    current_dir = os.path.dirname(os.path.abspath(__file__))
    flonetic_root = os.path.abspath(os.path.join(current_dir, "..", "..", "..", "..", "..", ".."))
    python_path = os.path.join(flonetic_root, ".venv", "bin", "python")
    server_path = os.path.join(flonetic_root, "python", "packages", "libs", "fivetran-mcp", "server.py")

    server_params = StdioServerParameters(
        command=python_path,
        args=[server_path],
        env={
            "FIVETRAN_API_KEY": state["fivetran_api_key"],
            "FIVETRAN_API_SECRET": state["fivetran_api_secret"],
            "FIVETRAN_ALLOW_WRITES": "true",
        }
    )

    logger.info(f"Connecting to live Fivetran MCP server for tool '{tool_name}'...")
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name=tool_name, arguments=arguments)
            
            if not result or not result.content:
                return {"error": "Empty response from MCP server"}
            
            text_data = result.content[0].text
            try:
                return json.loads(text_data)
            except json.JSONDecodeError:
                return {"raw_text": text_data}

class ModePayload(BaseModel):
    simulate: bool
    fivetran_api_key: Optional[str] = None
    fivetran_api_secret: Optional[str] = None
    gemini_api_key: Optional[str] = None

class ChatMessage(BaseModel):
    role: str
    content: str

class ChatPayload(BaseModel):
    message: str
    history: List[ChatMessage]

@app.get("/api/state")
async def get_state():
    """Retrieve current connections, mode, activity logs, and business KPIs."""
    if state["simulate"]:
        connections = list(simulator.connections.values())
        logs = simulator.get_logs()
        kpis = {
            "revenue": simulator.get_revenue_metrics(),
            "returns": simulator.get_return_rates()
        }
    else:
        try:
            res = await call_live_mcp_tool(
                "list_connections",
                {"schema_file": "open-api-definitions/connections/list_connections.json"}
            )
            connections = res.get("data", {}).get("items", [])
            logs = [{"timestamp": c.get("succeeded_at") or c.get("failed_at") or "", "connector_id": c.get("id"), "message": f"Connection service: {c.get('service')}. Setup status: {c.get('status', {}).get('setup_state')}"} for c in connections]
            # In live mode we return blank or default e-commerce KPIs unless we query them
            kpis = {
                "revenue": {"shopify_us_sales": 0, "shopify_eu_sales": 0, "stripe_refunds": 0, "net_revenue": 0, "is_eu_syncing": False},
                "returns": {}
            }
        except Exception as e:
            logger.error(f"Error fetching live Fivetran connections: {e}")
            connections = []
            logs = [{"timestamp": "", "connector_id": "error", "message": f"Failed to fetch live connections: {str(e)}"}]
            kpis = {"revenue": {}, "returns": {}}

    return {
        "simulate": state["simulate"],
        "has_credentials": bool(state["fivetran_api_key"] and state["fivetran_api_secret"]),
        "connections": connections,
        "logs": logs,
        "kpis": kpis,
        "quickstart_models": simulator.quickstart_models if state["simulate"] else {}
    }

@app.post("/api/mode")
async def toggle_mode(payload: ModePayload):
    """Toggle between simulation and live modes and update credentials."""
    state["simulate"] = payload.simulate
    
    if payload.fivetran_api_key is not None:
        state["fivetran_api_key"] = payload.fivetran_api_key
    if payload.fivetran_api_secret is not None:
        state["fivetran_api_secret"] = payload.fivetran_api_secret
    if payload.gemini_api_key is not None:
        state["gemini_api_key"] = payload.gemini_api_key
        
    logger.info(f"Mode updated: Simulate={state['simulate']}")
    return {"status": "ok", "simulate": state["simulate"]}

class ActionPayload(BaseModel):
    connection_id: str

@app.post("/api/connect_card")
async def generate_connect_card(payload: ActionPayload):
    """Generate a Fivetran Connect Card URL for onboarding."""
    if state["simulate"]:
        res = simulator.generate_connect_card(payload.connection_id)
        return res
    else:
        # In live mode, we'd call the MCP tool: create_connect_card
        res = await call_live_mcp_tool(
            "create_connect_card",
            {
                "schema_file": "open-api-definitions/connections/create_connect_card.json",
                "connection_id": payload.connection_id,
                "request_body": "{}"
            }
        )
        return res

@app.post("/api/provision_quickstarts")
async def provision_quickstarts(payload: ActionPayload):
    """Automatically deploy Fivetran Quickstart dbt models for a connection."""
    if state["simulate"]:
        res = simulator.provision_quickstart_models(payload.connection_id)
        return res
    else:
        # In live mode, we'd call create_transformation MCP tool using the appropriate package_id
        res = await call_live_mcp_tool(
            "create_transformation",
            {
                "schema_file": "open-api-definitions/transformations/create_transformation.json",
                "request_body": json.dumps({
                    "type": "QUICKSTART",
                    "package_id": "shopify_package_id", # Simulated package ID
                    "connection_id": payload.connection_id
                })
            }
        )
        return res

@app.post("/api/chat")
async def chat_with_agent(payload: ChatPayload):
    """Processes user chat, delegates tool execution to MCP / simulator, and returns response + trace."""
    gemini_key = state["gemini_api_key"] or os.getenv("GEMINI_API_KEY", "")
    if not gemini_key:
        raise HTTPException(
            status_code=400,
            detail="Gemini API Key is missing. Please set it in the settings panel or environment."
        )

    client = genai.Client(api_key=gemini_key)
    trace = []
    
    # ------------------------------------------------------------------------
    # DEFINING THE MCP & BUSINESS TOOL WRAPPERS
    # ------------------------------------------------------------------------
    async def list_connections() -> dict:
        """List all Fivetran e-commerce connections (like shopify_us, shopify_eu, stripe_payments) along with their sync statuses."""
        trace_entry = {"tool": "list_connections", "arguments": {}, "status": "running"}
        trace.append(trace_entry)
        try:
            if state["simulate"]:
                res = simulator.list_connections()
            else:
                res = await call_live_mcp_tool(
                    "list_connections",
                    {"schema_file": "open-api-definitions/connections/list_connections.json"}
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
            if state["simulate"]:
                res = simulator.get_connection_details(connection_id)
            else:
                res = await call_live_mcp_tool(
                    "get_connection_details",
                    {
                        "schema_file": "open-api-definitions/connections/connection_details.json",
                        "connection_id": connection_id
                    }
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
        shop: Optional[str] = None
    ) -> dict:
        """Update connection settings such as shopify shop domain name, paused state, or sync frequency."""
        args = {
            "connection_id": connection_id,
            "client_id": client_id,
            "client_secret": client_secret,
            "paused": paused,
            "sync_frequency": sync_frequency,
            "shop": shop
        }
        trace_entry = {"tool": "modify_connection", "arguments": args, "status": "running"}
        trace.append(trace_entry)
        try:
            body: Dict[str, Any] = {}
            config = {}
            if client_id: config["client_id"] = client_id
            if client_secret: config["client_secret"] = client_secret
            if shop: config["shop"] = shop
            
            if config:
                body["config"] = config
            if paused is not None:
                body["paused"] = paused
            if sync_frequency is not None:
                body["sync_frequency"] = sync_frequency

            if state["simulate"]:
                res = simulator.modify_connection(connection_id, body)
            else:
                res = await call_live_mcp_tool(
                    "modify_connection",
                    {
                        "schema_file": "open-api-definitions/connections/modify_connection.json",
                        "connection_id": connection_id,
                        "request_body": json.dumps(body)
                    }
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
            if state["simulate"]:
                res = simulator.sync_connection(connection_id)
            else:
                res = await call_live_mcp_tool(
                    "sync_connection",
                    {
                        "schema_file": "open-api-definitions/connections/sync_connection.json",
                        "connection_id": connection_id,
                        "request_body": "{}"
                    }
                )
            trace_entry["status"] = "success"
            trace_entry["result"] = res
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    async def get_connection_schema_config(connection_id: str) -> dict:
        """Get the schema and table configuration for a specific connection, showing which tables and columns are enabled for sync."""
        args = {"connection_id": connection_id}
        trace_entry = {"tool": "get_connection_schema_config", "arguments": args, "status": "running"}
        trace.append(trace_entry)
        try:
            if state["simulate"]:
                res = simulator.get_connection_schema_config(connection_id)
            else:
                res = await call_live_mcp_tool(
                    "get_connection_schema_config",
                    {
                        "schema_file": "open-api-definitions/connections/connection_schema_config.json",
                        "connection_id": connection_id
                    }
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
        enabled: bool
    ) -> dict:
        """Enable or disable sync for a specific column in a table of a connection schema."""
        args = {
            "connection_id": connection_id,
            "schema_name": schema_name,
            "table_name": table_name,
            "column_name": column_name,
            "enabled": enabled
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
                                    "enabled": enabled
                                }
                            }
                        }
                    }
                }
            }

            if state["simulate"]:
                res = simulator.modify_connection_schema_config(connection_id, body)
            else:
                res = await call_live_mcp_tool(
                    "modify_connection_schema_config",
                    {
                        "schema_file": "open-api-definitions/connections/modify_connection_schema_config.json",
                        "connection_id": connection_id,
                        "request_body": json.dumps(body)
                    }
                )
            trace_entry["status"] = "success"
            trace_entry["result"] = res
            return res
        except Exception as e:
            trace_entry["status"] = "error"
            trace_entry["error"] = str(e)
            raise e

    # --- CFO Business Tools ---
    async def get_revenue_metrics() -> dict:
        """Get the current net revenue, gross sales across storefronts (Shopify US, Shopify EU), and Stripe refunds."""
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
        """Get the return rates, items sold/refunded, and sizing feedback for e-commerce products (e.g. Red Hoodie, Blue Jeans) to analyze return cadence."""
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

    # ------------------------------------------------------------------------
    # AGENT CONVERSATION INITIALIZATION
    # ------------------------------------------------------------------------
    tools_list = [
        list_connections, 
        get_connection_details, 
        modify_connection, 
        sync_connection, 
        get_connection_schema_config, 
        modify_connection_schema_config,
        get_revenue_metrics,
        get_return_rates
    ]

    contents = []
    for msg in payload.history:
        contents.append(
            types.Content(
                role="user" if msg.role == "user" else "model",
                parts=[types.Part.from_text(text=msg.content)]
            )
        )
    contents.append(
        types.Content(role="user", parts=[types.Part.from_text(text=payload.message)])
    )

    system_instruction = (
        "You are Flonetic, a premium Virtual CFO and data flow co-pilot for e-commerce store owners.\n"
        "Your mission is to help merchants track their net revenue, manage returns, fix pipeline errors, and sync data.\n\n"
        "GUIDELINES:\n"
        "1. When the user asks about revenue or store performance, use the get_revenue_metrics tool first to check sales and net revenue. Explain if EU revenue is missing due to a sync failure.\n"
        "2. When the user asks about returns or refund cadence, use the get_return_rates tool to identify which products have sizing/stitching issues and high return rates.\n"
        "3. If shopify_eu is disconnected (failed setup test), explain that their consolidated revenue metrics are stale and suggest connecting shopify_eu by modifying its shop domain config.\n"
        "4. If shopify_us warns about schema drift, explain which columns (like phone_number, loyalty_tier, sizing_feedback) are disabled and ask to enable them. If the user agrees, enable them using modify_connection_schema_config.\n"
        "5. Speak in clear, friendly business/merchant terms, but stay capable of running the raw Fivetran tool chain behind the scenes."
    )

    try:
        logger.info("Sending e-commerce chat request to Gemini...")
        response = await client.aio.models.generate_content(
            model='gemini-2.5-flash',
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                tools=tools_list,
                temperature=0.1
            )
        )

        agent_text = response.text or ""
        logger.info(f"Gemini output: {agent_text}")

        updated_state = await get_state()

        return {
            "response": agent_text,
            "trace": trace,
            "state": updated_state
        }
    except Exception as e:
        logger.error(f"Error in Gemini chat: {e}")
        raise HTTPException(status_code=500, detail=f"Gemini CFO Error: {str(e)}")

def main():
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)

if __name__ == "__main__":
    main()
