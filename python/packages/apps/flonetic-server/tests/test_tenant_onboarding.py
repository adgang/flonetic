import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from flonetic_server.mcp_client import FivetranMCPError, _parse_mcp_result, _safe_client_error_message
from flonetic_server.routes import fivetran, owner
from flonetic_server.schemas import ActionPayload, SignupPayload
from flonetic_server.tenants import (
    create_tenant_runtime,
    resolve_tenant,
    store_public_view,
    tenants,
)


@pytest.fixture(autouse=True)
def isolated_tenants(monkeypatch):
    snapshot = tenants.copy()
    monkeypatch.setattr("flonetic_server.tenants._tenant_db", None)
    monkeypatch.delenv("FIVETRAN_API_KEY", raising=False)
    monkeypatch.delenv("FIVETRAN_API_SECRET", raising=False)
    yield
    tenants.clear()
    tenants.update(snapshot)


def run_async(awaitable):
    return asyncio.run(awaitable)


def signup_payload(**overrides) -> SignupPayload:
    values = {
        "owner_name": "Ada Lovelace",
        "owner_email": "ada@example.com",
        "business_name": "Ada Store",
        "shop_domain": "ada-store.myshopify.com",
    }
    values.update(overrides)
    return SignupPayload(**values)


def test_signup_creates_tenant_owner_and_shopify_store_runtime():
    session = run_async(owner.signup_owner(signup_payload()))

    assert session["session"] == {"tenant_id": "ada-store", "created": True}
    assert session["owner"]["email"] == "ada@example.com"
    assert session["tenant"]["id"] == "ada-store"
    assert session["tenant"]["store_count"] == 1
    assert session["stores"][0]["service"] == "shopify"
    assert session["stores"][0]["shop_domain"] == "ada-store.myshopify.com"
    assert session["stores"][0]["connection_id"] == "shopify_ada_store"

    runtime = resolve_tenant("ada-store")
    assert runtime["owner"]["name"] == "Ada Lovelace"
    assert runtime["stores"][0]["id"] == "ada-store-primary"


def test_duplicate_signup_selects_existing_workspace_safely():
    payload = signup_payload()
    created = run_async(owner.signup_owner(payload))
    selected = run_async(owner.signup_owner(payload))

    assert created["session"]["created"] is True
    assert selected["session"]["created"] is False
    assert selected["session"]["tenant_id"] == created["session"]["tenant_id"]
    assert len([tenant_id for tenant_id in tenants if tenant_id == "ada-store"]) == 1


@pytest.mark.parametrize(
    ("shop_domain", "expected_shop"),
    [
        ("HTTPS://MixedCase-Shop.MyShopify.com/admin", "mixedcase-shop"),
        ("mixedcase-shop.myshopify.com", "mixedcase-shop"),
        ("HTTPS://CustomDomain.Example.com:443/path", "customdomain.example.com"),
    ],
)
def test_shopify_shop_domain_normalization(shop_domain, expected_shop):
    assert fivetran._normalize_shopify_shop(shop_domain) == expected_shop


def test_live_store_public_view_exposes_real_fivetran_connection_id():
    runtime = create_tenant_runtime(
        "live-store",
        "Live Store",
        "Shopify merchant",
        "Owner",
        "owner@example.com",
        [
            {
                "id": "live-store-primary",
                "name": "Live Store",
                "service": "shopify",
                "shop_domain": "live-store.myshopify.com",
                "connection_id": "shopify_live_store",
                "fivetran_connection_id": "real_fivetran_connection",
            }
        ],
        simulate=False,
    )

    public_store = store_public_view(runtime, runtime["stores"][0])

    assert public_store["connection_id"] == "shopify_live_store"
    assert public_store["fivetran_connection_id"] == "real_fivetran_connection"
    assert public_store["connection_status"] == "NOT_CONFIGURED"


def test_tenant_store_lookup_is_scoped_to_resolved_runtime():
    tenant_a = create_tenant_runtime(
        "tenant-a",
        "Tenant A",
        "Shopify merchant",
        "Owner A",
        "a@example.com",
        [
            {
                "id": "tenant-a-primary",
                "name": "Tenant A",
                "service": "shopify",
                "shop_domain": "tenant-a.myshopify.com",
                "connection_id": "shopify_tenant_a",
            }
        ],
        simulate=False,
    )
    tenant_b = create_tenant_runtime(
        "tenant-b",
        "Tenant B",
        "Shopify merchant",
        "Owner B",
        "b@example.com",
        [
            {
                "id": "tenant-b-primary",
                "name": "Tenant B",
                "service": "shopify",
                "shop_domain": "tenant-b.myshopify.com",
                "connection_id": "shopify_tenant_b",
            }
        ],
        simulate=False,
    )
    tenants["tenant-a"] = tenant_a
    tenants["tenant-b"] = tenant_b

    assert resolve_tenant("tenant-a")["owner"]["email"] == "a@example.com"
    with pytest.raises(HTTPException) as exc_info:
        fivetran._store_for_connection(resolve_tenant("tenant-a"), "shopify_tenant_b")

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail["tenant_id"] == "tenant-a"
    assert exc_info.value.detail["connection_id"] == "shopify_tenant_b"


def test_live_signup_does_not_call_ensure_live_connection(monkeypatch):
    monkeypatch.setenv("FIVETRAN_API_KEY", "key")
    monkeypatch.setenv("FIVETRAN_API_SECRET", "secret")

    session = run_async(owner.signup_owner(signup_payload(business_name="Live Signup", shop_domain="live-signup.myshopify.com")))

    assert session["session"]["created"] is True
    assert "fivetran_connection_id" not in resolve_tenant("live-signup")["stores"][0]


def test_setup_flowgent_calls_ensure_live_connection(monkeypatch):
    runtime = create_tenant_runtime(
        "setup-tenant",
        "Setup Tenant",
        "Shopify merchant",
        "Owner",
        "owner@example.com",
        [
            {
                "id": "setup-tenant-primary",
                "name": "Setup Tenant",
                "service": "shopify",
                "shop_domain": "setup-tenant.myshopify.com",
                "connection_id": "shopify_setup_tenant",
            }
        ],
        simulate=False,
    )
    tenants["setup-tenant"] = runtime
    calls = []

    async def fake_ensure_live_connection(current_runtime, connection_id):
        calls.append((current_runtime["id"], connection_id))
        current_runtime["stores"][0]["fivetran_connection_id"] = "real_setup_connection"
        return "real_setup_connection"

    monkeypatch.setattr(fivetran, "ensure_live_connection", fake_ensure_live_connection)

    response = run_async(
        fivetran.setup_flowgent(
            ActionPayload(connection_id="shopify_setup_tenant"),
            "setup-tenant",
        )
    )

    assert calls == [("setup-tenant", "shopify_setup_tenant")]
    assert response["status"] == "ready"
    assert response["fivetran_connection_id"] == "real_setup_connection"
    assert response["stores"][0]["fivetran_connection_id"] == "real_setup_connection"


def test_ensure_live_connection_persists_returned_fivetran_connection_id(monkeypatch):
    runtime = create_tenant_runtime(
        "live-tenant",
        "Live Tenant",
        "Shopify merchant",
        "Owner",
        "owner@example.com",
        [
            {
                "id": "live-tenant-primary",
                "name": "Live Tenant",
                "service": "shopify",
                "shop_domain": "live-tenant.myshopify.com",
                "connection_id": "shopify_live_tenant",
            }
        ],
        simulate=False,
        table_id=42,
    )
    tenants["live-tenant"] = runtime

    async def fake_group(current_runtime):
        assert current_runtime["table_id"] == 42
        return "group_42"

    async def fake_call(current_runtime, tool, args):
        if tool == "list_connections":
            return {"data": {"items": []}}
        if tool == "create_connection":
            return {"data": {"id": "real_live_connection"}}
        raise AssertionError(f"unexpected tool {tool}")

    monkeypatch.setattr(fivetran, "ensure_tenant_group", fake_group)
    monkeypatch.setattr(fivetran, "call_live_mcp_tool", fake_call)

    fivetran_connection_id = run_async(fivetran.ensure_live_connection(runtime, "shopify_live_tenant"))

    assert fivetran_connection_id == "real_live_connection"
    assert runtime["stores"][0]["fivetran_connection_id"] == "real_live_connection"


def test_connect_card_uses_stored_real_fivetran_connection_id(monkeypatch):
    runtime = create_tenant_runtime(
        "card-tenant",
        "Card Tenant",
        "Shopify merchant",
        "Owner",
        "owner@example.com",
        [
            {
                "id": "card-tenant-primary",
                "name": "Card Tenant",
                "service": "shopify",
                "shop_domain": "card-tenant.myshopify.com",
                "connection_id": "shopify_card_tenant",
                "fivetran_connection_id": "real_card_connection",
            }
        ],
        simulate=False,
        fivetran_group_id="group_card",
    )
    tenants["card-tenant"] = runtime
    calls = []

    async def fake_call(current_runtime, tool, args):
        calls.append((tool, args))
        if tool == "create_connect_card":
            return {"data": {"uri": "https://fivetran.example/connect"}}
        raise AssertionError(f"unexpected tool {tool}")

    monkeypatch.setattr(fivetran, "call_live_mcp_tool", fake_call)

    response = run_async(fivetran.generate_connect_card(ActionPayload(connection_id="shopify_card_tenant"), "card-tenant"))

    assert response["data"]["uri"] == "https://fivetran.example/connect"
    assert calls[0][0] == "create_connect_card"
    assert calls[0][1]["connection_id"] == "real_card_connection"


def test_structured_fivetran_errors_are_returned_cleanly(monkeypatch):
    runtime = create_tenant_runtime(
        "error-tenant",
        "Error Tenant",
        "Shopify merchant",
        "Owner",
        "owner@example.com",
        [
            {
                "id": "error-tenant-primary",
                "name": "Error Tenant",
                "service": "shopify",
                "shop_domain": "error-tenant.myshopify.com",
                "connection_id": "shopify_error_tenant",
            }
        ],
        simulate=False,
    )

    async def fake_group(current_runtime):
        return "group_error"

    async def fake_call(current_runtime, tool, args):
        raise FivetranMCPError("Fivetran list failed", tool_name=tool, code="tool_call_failed")

    monkeypatch.setattr(fivetran, "ensure_tenant_group", fake_group)
    monkeypatch.setattr(fivetran, "call_live_mcp_tool", fake_call)

    with pytest.raises(HTTPException) as exc_info:
        run_async(fivetran.ensure_live_connection(runtime, "shopify_error_tenant"))

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == {
        "code": "fivetran_connection_list_failed",
        "message": "Fivetran list failed",
        "connection_id": "shopify_error_tenant",
        "tenant_id": "error-tenant",
    }


def test_fivetran_error_detail_preserves_rate_limit_metadata(monkeypatch):
    runtime = create_tenant_runtime(
        "limited-tenant",
        "Limited Tenant",
        "Shopify merchant",
        "Owner",
        "owner@example.com",
        [
            {
                "id": "limited-tenant-primary",
                "name": "Limited Tenant",
                "service": "shopify",
                "shop_domain": "limited-tenant.myshopify.com",
                "connection_id": "shopify_limited_tenant",
            }
        ],
        simulate=False,
    )

    async def fake_group(current_runtime):
        return "group_limited"

    async def fake_call(current_runtime, tool, args):
        raise FivetranMCPError(
            "Fivetran API error: 429 - Max API calls allowed",
            tool_name=tool,
            code="tool_call_failed",
            metadata={
                "rate_limit_headers": {"retry-after": "3600"},
                "retry_after_seconds": 3600,
            },
        )

    monkeypatch.setattr(fivetran, "ensure_tenant_group", fake_group)
    monkeypatch.setattr(fivetran, "call_live_mcp_tool", fake_call)

    with pytest.raises(HTTPException) as exc_info:
        run_async(fivetran.ensure_live_connection(runtime, "shopify_limited_tenant"))

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail["code"] == "fivetran_connection_list_failed"
    assert exc_info.value.detail["retry_after_seconds"] == 3600
    assert exc_info.value.detail["rate_limit_headers"] == {"retry-after": "3600"}


def test_mcp_result_parses_rate_limit_suffix():
    result = SimpleNamespace(
        content=[
            SimpleNamespace(
                text=(
                    "Fivetran API error: 429 - Max API calls allowed "
                    '| rate_limit={"retry-after": "120", "x-ratelimit-remaining": "0"}'
                )
            )
        ],
        isError=False,
    )

    with pytest.raises(FivetranMCPError) as exc_info:
        _parse_mcp_result(
            result,
            "list_groups",
            {
                "fivetran_api_key": "key",
                "fivetran_api_secret": "secret",
            },
        )

    assert str(exc_info.value) == "Fivetran API error: 429 - Max API calls allowed"
    assert exc_info.value.metadata["retry_after_seconds"] == 120
    assert exc_info.value.metadata["rate_limit_headers"] == {
        "retry-after": "120",
        "x-ratelimit-remaining": "0",
    }


def test_mcp_client_error_message_unwraps_exception_groups():
    grouped_error = ExceptionGroup(
        "unhandled errors in a TaskGroup",
        [
            RuntimeError("Fivetran API error: 403 - account cannot list groups"),
        ],
    )

    message = _safe_client_error_message(
        grouped_error,
        {
            "fivetran_api_key": "key",
            "fivetran_api_secret": "secret",
        },
    )

    assert "TaskGroup" not in message
    assert "Fivetran API error: 403" in message
    assert "account cannot list groups" in message
