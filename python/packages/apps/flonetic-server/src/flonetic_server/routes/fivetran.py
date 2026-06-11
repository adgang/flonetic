import json
import logging
import os
from typing import Optional
from urllib.parse import urlparse

from fastapi import APIRouter, Header, HTTPException

from flonetic_server.fivetran_groups import ensure_tenant_group
from flonetic_server.mcp_client import FivetranMCPError, call_live_mcp_tool
from flonetic_server.schemas import ActionPayload
from flonetic_server.tenants import (
    find_store_by_connection_id,
    persist_store_connection_id,
    resolve_tenant,
    store_public_view,
    tenant_public_view,
)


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


def _store_for_connection(runtime: dict, connection_id: str) -> dict:
    store = find_store_by_connection_id(runtime, connection_id)
    if not store:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "tenant_store_not_found",
                "message": f"Connection '{connection_id}' is not configured for tenant '{runtime['id']}'.",
                "connection_id": connection_id,
                "tenant_id": runtime["id"],
            },
        )
    return store


def _build_shopify_connection_request_body(connection_id: str, group_id: str, store: dict) -> dict:
    config = {"schema": _destination_schema_for_connection(connection_id)}
    if not store.get("shop_domain"):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "missing_shop_domain",
                "message": (
                    f"Missing Shopify store metadata for connection '{connection_id}'. "
                    "Add a tenant store with shop_domain before generating a Connect Card."
                ),
                "connection_id": connection_id,
            },
        )
    config["shop"] = _normalize_shopify_shop(store["shop_domain"])

    return {
        "service": "shopify",
        "group_id": group_id,
        "config": config,
        "paused": True,
        "run_setup_tests": False,
        "destination_schema_names": "FIVETRAN_NAMING",
    }


def _build_square_connection_request_body(connection_id: str, group_id: str) -> dict:
    return {
        "service": "square",
        "group_id": group_id,
        "config": {"schema": _destination_schema_for_connection(connection_id)},
        "paused": True,
        "run_setup_tests": False,
        "destination_schema_names": "FIVETRAN_NAMING",
    }


def _build_connection_request_body(connection_id: str, group_id: str, store: Optional[dict]) -> dict:
    service = _source_service_for_connection(connection_id)
    if service == "shopify":
        if not store:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "tenant_store_not_found",
                    "message": f"Connection '{connection_id}' is not configured for this tenant.",
                    "connection_id": connection_id,
                },
            )
        return _build_shopify_connection_request_body(connection_id, group_id, store)
    return _build_square_connection_request_body(connection_id, group_id)


def _build_connect_card_request_body() -> dict:
    public_base_url = os.getenv("FLONETIC_PUBLIC_BASE_URL", "").strip().rstrip("/")
    if not public_base_url:
        return {}
    return {"connect_card_config": {"redirect_uri": f"{public_base_url}/owner"}}


def _extract_connection_id(response: dict) -> Optional[str]:
    data = response.get("data", {})
    if isinstance(data, dict):
        connection_id = data.get("id")
        if isinstance(connection_id, str) and connection_id.strip():
            return connection_id.strip()
    return None


def _connection_schema(connection: dict) -> Optional[str]:
    schema = connection.get("schema")
    if isinstance(schema, str) and schema:
        return schema
    config = connection.get("config")
    if isinstance(config, dict):
        config_schema = config.get("schema")
        if isinstance(config_schema, str) and config_schema:
            return config_schema
    return None


def _connection_matches_target(connection: dict, connection_id: str, group_id: str, service: str) -> bool:
    if connection.get("id") == connection_id:
        return True
    return (
        connection.get("group_id") == group_id
        and str(connection.get("service", "")).lower() == service
        and _connection_schema(connection) == _destination_schema_for_connection(connection_id)
    )


def _fivetran_error_detail(
    code: str,
    message: str,
    *,
    connection_id: str,
    tenant_id: str,
    fivetran_error: Optional[FivetranMCPError] = None,
) -> dict:
    detail = {
        "code": code,
        "message": message,
        "connection_id": connection_id,
        "tenant_id": tenant_id,
    }
    if fivetran_error:
        for key in ("rate_limit_headers", "retry_after_seconds", "retry_after_at"):
            if key in fivetran_error.metadata:
                detail[key] = fivetran_error.metadata[key]
    return detail


async def ensure_live_connection(runtime: dict, connection_id: str) -> str:
    """Create or resolve the live Fivetran connection for a tenant store."""
    store = find_store_by_connection_id(runtime, connection_id)
    desired_connection_id = store.get("connection_id") if store else connection_id
    source_service = (store or {}).get("service") or _source_service_for_connection(desired_connection_id)
    store = _store_for_connection(runtime, desired_connection_id) if source_service == "shopify" else None

    try:
        logger.info("Ensuring tenant Fivetran group before creating connection...")
        group_id = await ensure_tenant_group(runtime)
    except FivetranMCPError as e:
        logger.error("Error ensuring tenant group: %s", e)
        raise HTTPException(
            status_code=502,
            detail=_fivetran_error_detail(
                "fivetran_group_resolution_failed",
                str(e),
                connection_id=desired_connection_id,
                tenant_id=runtime["id"],
                fivetran_error=e,
            ),
        ) from e
    except Exception as e:
        logger.error("Error ensuring tenant group: %s", e)
        raise HTTPException(
            status_code=502,
            detail=_fivetran_error_detail(
                "fivetran_group_resolution_failed",
                (
                    "Could not create or resolve the tenant Fivetran group. "
                    "Confirm the API credentials can create groups, then retry."
                ),
                connection_id=desired_connection_id,
                tenant_id=runtime["id"],
            ),
        ) from e

    connection_request_body = _build_connection_request_body(desired_connection_id, group_id, store)
    service = connection_request_body["service"]
    fivetran_connection_id = (store or {}).get("fivetran_connection_id")

    if fivetran_connection_id:
        return fivetran_connection_id

    try:
        logger.info("Checking if live connection '%s' already exists...", desired_connection_id)
        conns_res = await call_live_mcp_tool(
            runtime,
            "list_connections",
            {"schema_file": "open-api-definitions/connections/list_connections.json"},
        )
        existing_conns = conns_res.get("data", {}).get("items", [])
        for connection in existing_conns:
            if _connection_matches_target(connection, desired_connection_id, group_id, service):
                fivetran_connection_id = connection.get("id")
                break
    except FivetranMCPError as e:
        logger.error("Error listing live connections: %s", e)
        raise HTTPException(
            status_code=502,
            detail=_fivetran_error_detail(
                "fivetran_connection_list_failed",
                str(e),
                connection_id=desired_connection_id,
                tenant_id=runtime["id"],
                fivetran_error=e,
            ),
        ) from e

    if not fivetran_connection_id:
        try:
            logger.info(
                f"Creating live Fivetran connection '{desired_connection_id}' "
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
            fivetran_connection_id = _extract_connection_id(conn_create_res)
            if not fivetran_connection_id:
                raise RuntimeError("Fivetran connection creation did not return a connection id.")
            logger.info("Connection created: %s", fivetran_connection_id)
        except HTTPException:
            raise
        except FivetranMCPError as e:
            logger.error("Error creating connection: %s", e)
            raise HTTPException(
                status_code=502,
                detail=_fivetran_error_detail(
                    "fivetran_connection_creation_failed",
                    str(e),
                    connection_id=desired_connection_id,
                    tenant_id=runtime["id"],
                    fivetran_error=e,
                ),
            ) from e
        except Exception as e:
            logger.error("Error creating connection: %s", e)
            raise HTTPException(
                status_code=502,
                detail=_fivetran_error_detail(
                    "fivetran_connection_creation_failed",
                    f"Could not create Fivetran connection '{desired_connection_id}': {e}",
                    connection_id=desired_connection_id,
                    tenant_id=runtime["id"],
                ),
            ) from e

    persist_store_connection_id(runtime, desired_connection_id, fivetran_connection_id)
    return fivetran_connection_id


@router.post("/api/setup_flowgent")
async def setup_flowgent(
    payload: ActionPayload,
    x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant"),
):
    """Explicitly prepare the tenant's live data-flow source before authorization."""
    runtime = resolve_tenant(x_flonetic_tenant)
    if runtime["simulate"]:
        return {
            "status": "simulated",
            "tenant": tenant_public_view(runtime),
            "stores": [store_public_view(runtime, store) for store in runtime["stores"]],
        }

    fivetran_connection_id = await ensure_live_connection(runtime, payload.connection_id)
    return {
        "status": "ready",
        "fivetran_connection_id": fivetran_connection_id,
        "tenant": tenant_public_view(runtime),
        "stores": [store_public_view(runtime, store) for store in runtime["stores"]],
    }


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
    fivetran_connection_id = await ensure_live_connection(runtime, connection_id)

    logger.info("Generating Connect Card token for connection '%s'...", fivetran_connection_id)
    try:
        connect_card_res = await call_live_mcp_tool(
            runtime,
            "create_connect_card",
            {
                "schema_file": "open-api-definitions/connections/connect_card.json",
                "connection_id": fivetran_connection_id,
                "request_body": json.dumps(_build_connect_card_request_body()),
            },
        )
    except FivetranMCPError as e:
        logger.error("Error generating Connect Card: %s", e)
        raise HTTPException(
            status_code=502,
            detail=_fivetran_error_detail(
                "fivetran_connect_card_failed",
                str(e),
                connection_id=connection_id,
                tenant_id=runtime["id"],
                fivetran_error=e,
            ),
        ) from e

    if not connect_card_res.get("data", {}).get("uri"):
        raise HTTPException(
            status_code=502,
            detail=_fivetran_error_detail(
                "fivetran_connect_card_missing_uri",
                "Fivetran created a Connect Card response without a launch URI.",
                connection_id=connection_id,
                tenant_id=runtime["id"],
            ),
        )
    return connect_card_res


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
