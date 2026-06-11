import asyncio
import json

import pytest

from flonetic_server.flowgent_adk import get_workspace_state, list_data_connections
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
