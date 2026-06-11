import asyncio
import json

import pytest

from flonetic_server.flowgent_adk import (
    diagnose_pipeline,
    get_source_status,
    get_storefront_sources,
    get_workspace_state,
    inspect_schema_drift,
    list_data_connections,
)
from flonetic_server.flowgent_runner import redact_trace_value
from flonetic_server.flowgent_tools_cli import redact_output, run_cli
from flonetic_server.tenants import create_tenant_runtime, tenants


class ToolContextStub:
    def __init__(self, tenant_id: str | None):
        self.state = {"tenant_id": tenant_id}


def run_async(awaitable):
    return asyncio.run(awaitable)


@pytest.fixture(autouse=True)
def isolated_tenants(monkeypatch):
    snapshot = tenants.copy()
    monkeypatch.setattr("flonetic_server.tenants._tenant_db", None)
    yield
    tenants.clear()
    tenants.update(snapshot)


def test_workspace_state_uses_tenant_from_tool_context():
    runtime = create_tenant_runtime(
        "agent-tenant",
        "Agent Tenant",
        "Shopify merchant",
        "Owner",
        "owner@example.com",
        [
            {
                "id": "agent-tenant-primary",
                "name": "Agent Tenant",
                "service": "shopify",
                "shop_domain": "agent-tenant.myshopify.com",
                "connection_id": "shopify_agent_tenant",
            }
        ],
        simulate=True,
    )
    tenants["agent-tenant"] = runtime

    state = run_async(get_workspace_state(ToolContextStub("agent-tenant")))

    assert state["tenant"]["id"] == "agent-tenant"
    assert state["tenant"]["name"] == "Agent Tenant"
    assert state["simulate"] is True


def test_list_data_connections_uses_simulated_runtime_without_live_calls():
    runtime = create_tenant_runtime(
        "sim-agent",
        "Sim Agent",
        "Shopify merchant",
        "Owner",
        "owner@example.com",
        [
            {
                "id": "sim-agent-primary",
                "name": "Sim Agent",
                "service": "shopify",
                "shop_domain": "sim-agent.myshopify.com",
                "connection_id": "shopify_sim_agent",
            }
        ],
        simulate=True,
    )
    tenants["sim-agent"] = runtime

    response = run_async(list_data_connections(ToolContextStub("sim-agent")))

    assert response["status"] == "success"
    assert response["data"]["items"]


def test_get_storefront_sources_uses_tenant_runtime():
    runtime = create_tenant_runtime(
        "source-agent",
        "Source Agent",
        "Shopify merchant",
        "Owner",
        "owner@example.com",
        [
            {
                "id": "source-agent-primary",
                "name": "Source Agent Store",
                "service": "shopify",
                "shop_domain": "source-agent.myshopify.com",
                "connection_id": "shopify_us",
            }
        ],
        simulate=True,
    )
    tenants["source-agent"] = runtime

    response = run_async(get_storefront_sources(ToolContextStub("source-agent")))

    assert response["status"] == "success"
    assert response["tenant"]["id"] == "source-agent"
    assert response["data"]["items"][0]["connection_id"] == "shopify_us"
    assert response["data"]["items"][0]["connection_status"] == "CONNECTED"


def test_get_source_status_reports_failed_setup_tests():
    response = run_async(get_source_status("shopify_eu", ToolContextStub("northstar")))

    assert response["status"] == "success"
    assert response["source_status"]["has_failures"] is True
    assert response["failed_setup_tests"][0]["name"] == "API Authentication"


def test_inspect_schema_drift_reports_disabled_columns():
    response = run_async(inspect_schema_drift("shopify_us", ToolContextStub("northstar")))

    assert response["status"] == "success"
    assert response["needs_review"] is True
    assert response["disabled_column_count"] == 3
    assert {column["column"] for column in response["disabled_columns"]} == {
        "phone_number",
        "loyalty_tier",
        "sizing_feedback",
    }


def test_diagnose_pipeline_combines_status_schema_and_logs():
    response = run_async(diagnose_pipeline("shopify_eu", ToolContextStub("northstar")))

    assert response["status"] == "success"
    assert response["summary"] == "Issues found; review evidence and next steps."
    assert any("API Authentication" in issue for issue in response["issues"])
    assert response["recent_logs"][0]["connector_id"] == "shopify_eu"


def test_flowgent_tools_cli_outputs_workspace_state(capsys):
    runtime = create_tenant_runtime(
        "cli-agent",
        "CLI Agent",
        "Shopify merchant",
        "Owner",
        "owner@example.com",
        [
            {
                "id": "cli-agent-primary",
                "name": "CLI Agent",
                "service": "shopify",
                "shop_domain": "cli-agent.myshopify.com",
                "connection_id": "shopify_cli_agent",
            }
        ],
        simulate=True,
    )
    tenants["cli-agent"] = runtime

    exit_code = run_async(run_cli(["state", "--tenant", "cli-agent"]))
    output = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert output["tenant"]["id"] == "cli-agent"
    assert output["simulate"] is True


def test_flowgent_tools_cli_outputs_diagnosis(capsys):
    exit_code = run_async(run_cli(["diagnose", "shopify_eu"]))
    output = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert output["connection_id"] == "shopify_eu"
    assert output["source_status"]["source_status"]["has_failures"] is True


def test_flowgent_tools_cli_redacts_sensitive_output():
    assert {
        "api_key": "REDACTED",
        "nested": {"token_value": "REDACTED", "safe": "visible"},
    } == redact_output(
        {
            "api_key": "secret-key",
            "nested": {"token_value": "secret-token", "safe": "visible"},
        }
    )


def test_trace_redaction_removes_sensitive_values():
    result = redact_trace_value(
        {
            "api_key": "secret-key",
            "nested": {
                "refresh_token": "secret-token",
                "safe": "visible",
            },
        }
    )

    assert result == {
        "api_key": "REDACTED",
        "nested": {
            "refresh_token": "REDACTED",
            "safe": "visible",
        },
    }
