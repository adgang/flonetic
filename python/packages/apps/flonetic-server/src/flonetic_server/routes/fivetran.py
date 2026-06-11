import json
import logging
import os
from typing import Optional
from urllib.parse import urlparse

from fastapi import APIRouter, Header, HTTPException

from flonetic_server.mcp_client import call_live_mcp_tool
from flonetic_server.schemas import ActionPayload
from flonetic_server.tenants import find_store_by_connection_id, resolve_tenant


logger = logging.getLogger("flonetic.server")
router = APIRouter()


def _normalize_shopify_shop(shop_domain: str) -> str:
    domain = shop_domain.strip().lower()
    parsed = urlparse(domain if "://" in domain else f"https://{domain}")
    host = (parsed.netloc or parsed.path).split("/")[0].split(":")[0]
    if host.endswith(".myshopify.com"):
        return host.removesuffix(".myshopify.com")
    return host


def _destination_schema_for_connection(connection_id: str) -> str:
    if connection_id == "square_payments":
        return "square_payments_raw"
    return connection_id


def _source_service_for_connection(connection_id: str) -> str:
    source_name = connection_id.lower()
    if source_name.startswith("shopify"):
        return "shopify"
    if source_name.startswith("square"):
        return "square"
    raise HTTPException(
        status_code=400,
        detail=(
            f"Unsupported Fivetran source for connection '{connection_id}'. "
            "Supported connection ids must start with 'shopify' or 'square'."
        ),
    )


def _build_shopify_connection_request_body(connection_id: str, group_id: str, store: Optional[dict]) -> dict:
    config = {"schema": _destination_schema_for_connection(connection_id)}
    if not store or not store.get("shop_domain"):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Missing Shopify store metadata for connection '{connection_id}'. "
                "Add a tenant store with shop_domain before generating a Connect Card."
            ),
        )
    config["shop"] = _normalize_shopify_shop(store["shop_domain"])

    return {
        "service": "shopify",
        "group_id": group_id,
        "config": config,
    }


def _build_square_connection_request_body(connection_id: str, group_id: str) -> dict:
    return {
        "service": "square",
        "group_id": group_id,
        "config": {"schema": _destination_schema_for_connection(connection_id)},
    }


def _build_connection_request_body(connection_id: str, group_id: str, store: Optional[dict]) -> dict:
    service = _source_service_for_connection(connection_id)
    if service == "shopify":
        return _build_shopify_connection_request_body(connection_id, group_id, store)
    return _build_square_connection_request_body(connection_id, group_id)


def _build_connect_card_request_body() -> dict:
    public_base_url = os.getenv("FLONETIC_PUBLIC_BASE_URL", "").strip().rstrip("/")
    if not public_base_url:
        return {}
    return {"connect_card_config": {"redirect_uri": f"{public_base_url}/owner"}}


def _extract_group_id(groups: list) -> str:
    for group in groups:
        group_id = (group.get("id") or "").strip()
        if group_id:
            logger.info(f"Using existing Fivetran group: {group_id}")
            return group_id
    raise HTTPException(
        status_code=424,
        detail=(
            "No usable Fivetran destination group was returned. "
            "Create or finish setting up a destination in Fivetran, then retry."
        ),
    )


def _build_quickstart_request_body(package_id: str, connection_id: str) -> dict:
    return {
        "type": "QUICKSTART",
        "paused": False,
        "schedule": {
            "schedule_type": "INTEGRATED",
            "connection_ids": [connection_id],
        },
        "transformation_config": {
            "package_name": package_id,
            "connection_ids": [connection_id],
        },
    }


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
        try:
            logger.info("Fetching Fivetran destination groups...")
            groups_res = await call_live_mcp_tool(
                runtime,
                "list_groups",
                {"schema_file": "open-api-definitions/groups/list_all_groups.json"},
            )
            groups = groups_res.get("data", {}).get("items", [])
            group_id = _extract_group_id(groups)
        except Exception as e:
            logger.error(f"Error fetching groups: {e}")
            if isinstance(e, HTTPException):
                raise e
            raise HTTPException(
                status_code=502,
                detail=(
                    "Could not list Fivetran destination groups. "
                    "Confirm the API credentials can access a configured destination, then retry."
                ),
            )

        connection_request_body = _build_connection_request_body(connection_id, group_id, store)
        try:
            logger.info(
                f"Creating live Fivetran connection '{connection_id}' "
                f"for service '{connection_request_body['service']}'..."
            )
            conn_create_res = await call_live_mcp_tool(
                runtime,
                "create_connection",
                {
                    "schema_file": "open-api-definitions/connections/create_connection.json",
                    "request_body": json.dumps(connection_request_body),
                },
            )
            logger.info(f"Connection created: {conn_create_res}")
        except HTTPException:
            raise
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
            "request_body": json.dumps(_build_connect_card_request_body()),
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
            "request_body": json.dumps(_build_quickstart_request_body(package_id, payload.connection_id)),
        },
    )
