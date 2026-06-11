import os
import json
import logging
import asyncio
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, Header, HTTPException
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

DEFAULT_TENANT_ID = "northstar"


def create_tenant_runtime(
    tenant_id: str,
    name: str,
    segment: str,
    owner_name: str,
    owner_email: str,
    stores: List[Dict[str, str]],
    simulate: Optional[bool] = None,
) -> Dict[str, Any]:
    has_live_credentials = bool(os.getenv("FIVETRAN_API_KEY") and os.getenv("FIVETRAN_API_SECRET"))
    return {
        "id": tenant_id,
        "name": name,
        "segment": segment,
        "owner": {
            "name": owner_name,
            "email": owner_email,
        },
        "stores": stores,
        "simulate": not has_live_credentials if simulate is None else simulate,
        "fivetran_api_key": os.getenv("FIVETRAN_API_KEY", ""),
        "fivetran_api_secret": os.getenv("FIVETRAN_API_SECRET", ""),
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
                "id": "northstar-us",
                "name": "Northstar US",
                "region": "United States",
                "shop_domain": "northstar-us.myshopify.com",
                "connection_id": "shopify_us",
            },
            {
                "id": "northstar-eu",
                "name": "Northstar EU",
                "region": "European Union",
                "shop_domain": "northstar-eu.myshopify.com",
                "connection_id": "shopify_eu",
            },
        ],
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
                "region": "United States",
                "shop_domain": "harbor-home.myshopify.com",
                "connection_id": "shopify_us",
            },
            {
                "id": "harbor-eu",
                "name": "Harbor EU Outlet",
                "region": "European Union",
                "shop_domain": "harbor-eu.myshopify.com",
                "connection_id": "shopify_eu",
            },
        ],
    ),
}


def tenant_public_view(runtime: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": runtime["id"],
        "name": runtime["name"],
        "segment": runtime["segment"],
        "simulate": runtime["simulate"],
        "has_credentials": bool(runtime["fivetran_api_key"] and runtime["fivetran_api_secret"]),
    }


def store_public_view(runtime: Dict[str, Any], store: Dict[str, str]) -> Dict[str, Any]:
    connection = runtime["simulator"].connections.get(store["connection_id"], {})
    status = connection.get("status", {})
    return {
        **store,
        "service": "shopify",
        "connection_status": status.get("setup_state", "NOT_CONNECTED"),
        "sync_status": status.get("sync_state", "UNKNOWN"),
        "schema_status": status.get("update_state", "UNKNOWN"),
        "last_synced_at": connection.get("succeeded_at"),
    }


def find_store_by_connection_id(runtime: Dict[str, Any], connection_id: str) -> Optional[Dict[str, str]]:
    return next(
        (store for store in runtime["stores"] if store["connection_id"] == connection_id),
        None,
    )


def resolve_tenant(tenant_id: Optional[str]) -> Dict[str, Any]:
    resolved_id = tenant_id or DEFAULT_TENANT_ID
    if resolved_id not in tenants:
        raise HTTPException(status_code=404, detail=f"Tenant '{resolved_id}' not found")
    return tenants[resolved_id]

async def call_live_mcp_tool(runtime: Dict[str, Any], tool_name: str, arguments: dict) -> dict:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    if not runtime["fivetran_api_key"] or not runtime["fivetran_api_secret"]:
        raise ValueError("Live Fivetran API credentials are missing. Set them in Settings.")

    current_dir = os.path.dirname(os.path.abspath(__file__))
    flonetic_root = os.path.abspath(os.path.join(current_dir, "..", "..", "..", "..", "..", ".."))
    python_path = os.path.join(flonetic_root, ".venv", "bin", "python")
    server_path = os.path.join(flonetic_root, "python", "packages", "libs", "fivetran-mcp", "server.py")

    server_params = StdioServerParameters(
        command=python_path,
        args=[server_path],
        env={
            "FIVETRAN_API_KEY": runtime["fivetran_api_key"],
            "FIVETRAN_API_SECRET": runtime["fivetran_api_secret"],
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

class SignupPayload(BaseModel):
    owner_name: str
    owner_email: str
    business_name: str
    shop_domain: str

@app.get("/api/tenants")
async def list_tenants():
    """List available tenant workspaces for the demo UI."""
    return {"tenants": [tenant_public_view(runtime) for runtime in tenants.values()]}


@app.post("/api/signup")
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


@app.get("/api/me")
async def get_current_owner(x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant")):
    """Return the simulated signed-in store owner and their Shopify stores."""
    runtime = resolve_tenant(x_flonetic_tenant)
    return {
        "owner": runtime["owner"],
        "tenant": tenant_public_view(runtime),
        "stores": [store_public_view(runtime, store) for store in runtime["stores"]],
    }


@app.get("/api/state")
async def get_state(x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant")):
    """Retrieve current connections, mode, activity logs, and business KPIs."""
    runtime = resolve_tenant(x_flonetic_tenant)
    simulator = runtime["simulator"]

    if runtime["simulate"]:
        connections = list(simulator.connections.values())
        logs = simulator.get_logs()
        kpis = {
            "revenue": simulator.get_revenue_metrics(),
            "returns": simulator.get_return_rates()
        }
    else:
        try:
            res = await call_live_mcp_tool(
                runtime,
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
        "tenant": tenant_public_view(runtime),
        "simulate": runtime["simulate"],
        "has_credentials": bool(runtime["fivetran_api_key"] and runtime["fivetran_api_secret"]),
        "connections": connections,
        "logs": logs,
        "kpis": kpis,
        "quickstart_models": simulator.quickstart_models if runtime["simulate"] else {}
    }

@app.post("/api/mode")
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

class ActionPayload(BaseModel):
    connection_id: str

@app.post("/api/connect_card")
async def generate_connect_card(
    payload: ActionPayload,
    x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant"),
):
    """Generate a Fivetran Connect Card URL for onboarding."""
    runtime = resolve_tenant(x_flonetic_tenant)
    simulator = runtime["simulator"]

    if runtime["simulate"]:
        res = simulator.generate_connect_card(payload.connection_id)
        return res
    else:
        # In live mode:
        connection_id = payload.connection_id
        store = find_store_by_connection_id(runtime, connection_id)
        
        # 1. Check if connection already exists
        try:
            logger.info(f"Checking if live connection '{connection_id}' exists...")
            conns_res = await call_live_mcp_tool(
                runtime,
                "list_connections",
                {"schema_file": "open-api-definitions/connections/list_connections.json"}
            )
            existing_conns = conns_res.get("data", {}).get("items", [])
            conn_exists = any(c.get("id") == connection_id for c in existing_conns)
        except Exception as e:
            logger.error(f"Error listing live connections: {e}")
            conn_exists = False

        if not conn_exists:
            # 2. Get or create a destination group ID
            group_id = None
            try:
                logger.info("Fetching Fivetran destination groups...")
                groups_res = await call_live_mcp_tool(
                    runtime,
                    "list_groups",
                    {"schema_file": "open-api-definitions/groups/list_all_groups.json"}
                )
                groups = groups_res.get("data", {}).get("items", [])
                if groups:
                    group_id = groups[0].get("id")
                    logger.info(f"Using existing Fivetran group: {group_id}")
            except Exception as e:
                logger.error(f"Error fetching groups: {e}")

            if not group_id:
                try:
                    logger.info("Creating a new destination group 'Flonetic Analytics'...")
                    group_create_res = await call_live_mcp_tool(
                        runtime,
                        "create_group",
                        {
                            "schema_file": "open-api-definitions/groups/create_group.json",
                            "request_body": json.dumps({"name": f"{runtime['name']} Analytics"})
                        }
                    )
                    group_id = group_create_res.get("data", {}).get("id")
                    logger.info(f"Created group: {group_id}")
                except Exception as e:
                    logger.error(f"Error creating group: {e}")
                    raise HTTPException(
                        status_code=500,
                        detail=f"Could not resolve Fivetran destination group: {str(e)}"
                    )

            # 3. Create connection in Fivetran
            service = "shopify" if "shopify" in connection_id.lower() else "square"
            config = {}
            if service == "shopify" and store:
                config["shop"] = store["shop_domain"].replace(".myshopify.com", "")
            try:
                logger.info(f"Creating live Fivetran connection '{connection_id}' for service '{service}'...")
                conn_create_res = await call_live_mcp_tool(
                    runtime,
                    "create_connection",
                    {
                        "schema_file": "open-api-definitions/connections/create_connection.json",
                        "request_body": json.dumps({
                            "service": service,
                            "group_id": group_id,
                            "schema": connection_id,
                            "config": config
                        })
                    }
                )
                logger.info(f"Connection created: {conn_create_res}")
            except Exception as e:
                logger.error(f"Error creating connection: {e}")
                raise HTTPException(
                    status_code=500,
                    detail=f"Could not create Fivetran connection '{connection_id}': {str(e)}"
                )

        # 4. Generate the connect card
        logger.info(f"Generating Connect Card token for connection '{connection_id}'...")
        res = await call_live_mcp_tool(
            runtime,
            "create_connect_card",
            {
                "schema_file": "open-api-definitions/connections/connect_card.json",
                "connection_id": connection_id,
                "request_body": "{}"
            }
        )
        return res

@app.post("/api/provision_quickstarts")
async def provision_quickstarts(
    payload: ActionPayload,
    x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant"),
):
    """Automatically deploy Fivetran Quickstart dbt models for a connection."""
    runtime = resolve_tenant(x_flonetic_tenant)
    simulator = runtime["simulator"]

    if runtime["simulate"]:
        res = simulator.provision_quickstart_models(payload.connection_id)
        return res
    else:
        # In live mode:
        # Get connection details to find the service type
        try:
            conn_details = await call_live_mcp_tool(
                runtime,
                "get_connection_details",
                {
                    "schema_file": "open-api-definitions/connections/connection_details.json",
                    "connection_id": payload.connection_id
                }
            )
            service = conn_details.get("data", {}).get("service", "shopify")
        except Exception:
            service = "shopify"

        # List package metadata to find matching package definition ID
        package_id = None
        try:
            packages_res = await call_live_mcp_tool(
                runtime,
                "list_transformation_package_metadata",
                {"schema_file": "open-api-definitions/transformations/transformation_package_metadata_list.json"}
            )
            packages = packages_res.get("data", {}).get("items", [])
            for p in packages:
                p_id = p.get("id", "")
                if service.lower() in p_id.lower():
                    package_id = p_id
                    break
        except Exception as e:
            logger.error(f"Error fetching package metadata: {e}")

        if not package_id:
            # Fallback package IDs
            package_id = "shopify" if service == "shopify" else "stripe"

        logger.info(f"Provisioning Quickstart transformation for package '{package_id}'...")
        res = await call_live_mcp_tool(
            runtime,
            "create_transformation",
            {
                "schema_file": "open-api-definitions/transformations/create_transformation.json",
                "request_body": json.dumps({
                    "type": "QUICKSTART",
                    "package_id": package_id,
                    "connection_id": payload.connection_id
                })
            }
        )
        return res

@app.post("/api/chat")
async def chat_with_agent(
    payload: ChatPayload,
    x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant"),
):
    """Processes user chat, delegates tool execution to MCP / simulator, and returns response + trace."""
    runtime = resolve_tenant(x_flonetic_tenant)
    simulator = runtime["simulator"]
    gemini_key = runtime["gemini_api_key"] or os.getenv("GEMINI_API_KEY", "")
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
            if runtime["simulate"]:
                res = simulator.list_connections()
            else:
                res = await call_live_mcp_tool(
                    runtime,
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
            if runtime["simulate"]:
                res = simulator.get_connection_details(connection_id)
            else:
                res = await call_live_mcp_tool(
                    runtime,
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

            if runtime["simulate"]:
                res = simulator.modify_connection(connection_id, body)
            else:
                res = await call_live_mcp_tool(
                    runtime,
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
            if runtime["simulate"]:
                res = simulator.sync_connection(connection_id)
            else:
                res = await call_live_mcp_tool(
                    runtime,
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
            if runtime["simulate"]:
                res = simulator.get_connection_schema_config(connection_id)
            else:
                res = await call_live_mcp_tool(
                    runtime,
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

            if runtime["simulate"]:
                res = simulator.modify_connection_schema_config(connection_id, body)
            else:
                res = await call_live_mcp_tool(
                    runtime,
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
        f"You are currently operating inside the tenant workspace '{runtime['name']}' ({runtime['id']}).\n"
        "Never mix data, credentials, connection state, or recommendations across tenant workspaces.\n"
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

        updated_state = await get_state(x_flonetic_tenant=runtime["id"])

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
    host = os.getenv("FLONETIC_HOST", "0.0.0.0")
    port = int(os.getenv("FLONETIC_PORT", "8001"))
    uvicorn.run(app, host=host, port=port)

if __name__ == "__main__":
    main()
