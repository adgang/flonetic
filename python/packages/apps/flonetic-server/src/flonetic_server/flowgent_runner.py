from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Optional

from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from flonetic_server.flowgent_adk import root_agent
from flonetic_server.routes.state import build_state_payload
from flonetic_server.tenants import resolve_tenant


logger = logging.getLogger("flonetic.server")

APP_NAME = "app"
DEFAULT_USER_ID = "local_owner"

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

_session_service = InMemorySessionService()
_runner = Runner(
    agent=root_agent,
    app_name=APP_NAME,
    session_service=_session_service,
)


@dataclass(frozen=True)
class FlowgentResult:
    response: str
    trace: list[dict[str, Any]]
    state: dict[str, Any]
    session_id: str


def redact_trace_value(value: Any) -> Any:
    """Return a UI-safe copy of trace data without changing tool payloads."""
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


async def _get_or_create_session(
    *,
    user_id: str,
    session_id: Optional[str],
    tenant_id: Optional[str],
) -> str:
    runtime = resolve_tenant(tenant_id)
    state = {
        "tenant_id": runtime["id"],
        "tenant_name": runtime["name"],
        "mode": "simulate" if runtime["simulate"] else "live",
    }
    if session_id:
        existing_session = await _session_service.get_session(
            app_name=APP_NAME,
            user_id=user_id,
            session_id=session_id,
        )
        if existing_session:
            existing_session.state.update(state)
            return existing_session.id

    session = await _session_service.create_session(
        app_name=APP_NAME,
        user_id=user_id,
        state=state,
        session_id=session_id,
    )
    return session.id


def _event_text(event: Any) -> str:
    if not event.content or not event.content.parts:
        return ""
    text_parts = [part.text for part in event.content.parts if part.text]
    return "".join(text_parts).strip()


def _trace_from_events(events: list[Any]) -> list[dict[str, Any]]:
    trace_by_id: dict[str, dict[str, Any]] = {}
    ordered_trace: list[dict[str, Any]] = []

    for event in events:
        for call in event.get_function_calls():
            call_id = getattr(call, "id", None) or f"{call.name}-{len(ordered_trace)}"
            entry = {
                "tool": call.name,
                "arguments": redact_trace_value(dict(call.args or {})),
                "status": "running",
            }
            trace_by_id[call_id] = entry
            ordered_trace.append(entry)

        for response in event.get_function_responses():
            response_id = getattr(response, "id", None)
            entry = trace_by_id.get(response_id) if response_id else None
            if entry is None:
                entry = {
                    "tool": response.name,
                    "arguments": {},
                    "status": "running",
                }
                ordered_trace.append(entry)
            result = redact_trace_value(response.response or {})
            entry["status"] = (
                "error"
                if isinstance(result, dict) and result.get("error")
                else "success"
            )
            entry["result"] = result

    return ordered_trace


def _tenant_context_message(runtime: dict[str, Any], message: str) -> str:
    stores = [
        {
            "name": store.get("name"),
            "shop_domain": store.get("shop_domain"),
            "connection_id": store.get("connection_id"),
        }
        for store in runtime.get("stores", [])
    ]
    return (
        "Tenant context for this turn:\n"
        f"- tenant_id: {runtime['id']}\n"
        f"- tenant_name: {runtime['name']}\n"
        f"- mode: {'simulation' if runtime['simulate'] else 'live'}\n"
        f"- stores: {stores}\n\n"
        "You must answer only for this tenant. If asked about store identity, "
        "use get_storefront_sources before answering.\n\n"
        f"User message: {message}"
    )


async def run_flowgent(
    *,
    message: str,
    tenant_id: Optional[str],
    history: Optional[list[dict[str, str]]] = None,
    session_id: Optional[str] = None,
    user_id: str = DEFAULT_USER_ID,
) -> FlowgentResult:
    """Run Flowgent through ADK and return the frontend-friendly response shape."""
    runtime = resolve_tenant(tenant_id)
    resolved_session_id = await _get_or_create_session(
        user_id=user_id,
        session_id=session_id,
        tenant_id=runtime["id"],
    )
    if history:
        logger.debug(
            "Flowgent received %s history messages; ADK session events are the active conversation history.",
            len(history),
        )

    new_message = types.Content(
        role="user",
        parts=[types.Part.from_text(text=_tenant_context_message(runtime, message))],
    )

    events = [
        event
        async for event in _runner.run_async(
            new_message=new_message,
            user_id=user_id,
            session_id=resolved_session_id,
            run_config=RunConfig(streaming_mode=StreamingMode.SSE),
        )
    ]
    final_text = ""
    for event in events:
        if event.is_final_response():
            text = _event_text(event)
            if text:
                final_text = text

    if not final_text:
        final_text = "Flowgent did not return a response."

    logger.info("Flowgent completed session %s", resolved_session_id)
    return FlowgentResult(
        response=final_text,
        trace=_trace_from_events(events),
        state=await build_state_payload(runtime),
        session_id=resolved_session_id,
    )
