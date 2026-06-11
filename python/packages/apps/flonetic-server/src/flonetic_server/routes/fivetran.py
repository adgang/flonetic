import json
import logging
from typing import Optional

from fastapi import APIRouter, Header, HTTPException

from flonetic_server.mcp_client import call_live_mcp_tool
from flonetic_server.schemas import ActionPayload
from flonetic_server.tenants import find_store_by_connection_id, resolve_tenant


logger = logging.getLogger("flonetic.server")
router = APIRouter()


@router.post("/api/connect_card")
async def generate_connect_card(
    payload: ActionPayload,
    x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant"),
):
    """Generate a Fivetran Connect Card URL for onboarding."""
    runtime = resolve_tenant(x_flonetic_tenant)
    simulator = runtime["simulator"]

    if runtime["simulate"]:
        return simulator.generate_connect_card(payload.connection_id)

    connection_id = payload.connection_id
    store = find_store_by_connection_id(runtime, connection_id)

    try:
        logger.info(f"Checking if live connection '{connection_id}' exists...")
        conns_res = await call_live_mcp_tool(
            runtime,
            "list_connections",
            {"schema_file": "open-api-definitions/connections/list_connections.json"},
        )
        existing_conns = conns_res.get("data", {}).get("items", [])
        conn_exists = any(c.get("id") == connection_id for c in existing_conns)
    except Exception as e:
        logger.error(f"Error listing live connections: {e}")
        conn_exists = False

    if not conn_exists:
        group_id = None
        try:
            logger.info("Fetching Fivetran destination groups...")
            groups_res = await call_live_mcp_tool(
                runtime,
                "list_groups",
                {"schema_file": "open-api-definitions/groups/list_all_groups.json"},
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
                        "request_body": json.dumps({"name": f"{runtime['name']} Analytics"}),
                    },
                )
                group_id = group_create_res.get("data", {}).get("id")
                logger.info(f"Created group: {group_id}")
            except Exception as e:
                logger.error(f"Error creating group: {e}")
                raise HTTPException(
                    status_code=500,
                    detail=f"Could not resolve Fivetran destination group: {str(e)}",
                )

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
                    "request_body": json.dumps(
                        {
                            "service": service,
                            "group_id": group_id,
                            "schema": connection_id,
                            "config": config,
                        }
                    ),
                },
            )
            logger.info(f"Connection created: {conn_create_res}")
        except Exception as e:
            logger.error(f"Error creating connection: {e}")
            raise HTTPException(
                status_code=500,
                detail=f"Could not create Fivetran connection '{connection_id}': {str(e)}",
            )

    logger.info(f"Generating Connect Card token for connection '{connection_id}'...")
    return await call_live_mcp_tool(
        runtime,
        "create_connect_card",
        {
            "schema_file": "open-api-definitions/connections/connect_card.json",
            "connection_id": connection_id,
            "request_body": "{}",
        },
    )


@router.post("/api/provision_quickstarts")
async def provision_quickstarts(
    payload: ActionPayload,
    x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant"),
):
    """Automatically deploy Fivetran Quickstart dbt models for a connection."""
    runtime = resolve_tenant(x_flonetic_tenant)
    simulator = runtime["simulator"]

    if runtime["simulate"]:
        return simulator.provision_quickstart_models(payload.connection_id)

    try:
        conn_details = await call_live_mcp_tool(
            runtime,
            "get_connection_details",
            {
                "schema_file": "open-api-definitions/connections/connection_details.json",
                "connection_id": payload.connection_id,
            },
        )
        service = conn_details.get("data", {}).get("service", "shopify")
    except Exception:
        service = "shopify"

    package_id = None
    try:
        packages_res = await call_live_mcp_tool(
            runtime,
            "list_transformation_package_metadata",
            {"schema_file": "open-api-definitions/transformations/transformation_package_metadata_list.json"},
        )
        packages = packages_res.get("data", {}).get("items", [])
        for package in packages:
            candidate_id = package.get("id", "")
            if service.lower() in candidate_id.lower():
                package_id = candidate_id
                break
    except Exception as e:
        logger.error(f"Error fetching package metadata: {e}")

    if not package_id:
        package_id = "shopify" if service == "shopify" else "square"

    logger.info(f"Provisioning Quickstart transformation for package '{package_id}'...")
    return await call_live_mcp_tool(
        runtime,
        "create_transformation",
        {
            "schema_file": "open-api-definitions/transformations/create_transformation.json",
            "request_body": json.dumps(
                {
                    "type": "QUICKSTART",
                    "package_id": package_id,
                    "connection_id": payload.connection_id,
                }
            ),
        },
    )
