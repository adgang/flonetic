import logging
from typing import Optional

from fastapi import APIRouter, Header, HTTPException

from flonetic_server.flowgent_runner import run_flowgent
from flonetic_server.schemas import ChatPayload
from flonetic_server.tenants import resolve_tenant


logger = logging.getLogger("flonetic.server")
router = APIRouter()


@router.post("/api/chat")
async def chat_with_agent(
    payload: ChatPayload,
    x_flonetic_tenant: Optional[str] = Header(default=None, alias="X-Flonetic-Tenant"),
):
    """Run Flowgent through ADK and return a frontend-friendly response."""
    runtime = resolve_tenant(x_flonetic_tenant)
    try:
        owner_email = runtime.get("owner", {}).get("email") or "web_owner"
        result = await run_flowgent(
            message=payload.message,
            tenant_id=runtime["id"],
            history=[
                {"role": message.role, "content": message.content}
                for message in payload.history
            ],
            session_id=payload.session_id or f"web-{runtime['id']}",
            user_id=payload.user_id or owner_email,
        )
    except Exception as e:
        logger.exception("Flowgent ADK chat failed")
        raise HTTPException(status_code=500, detail=f"Flowgent Error: {e}") from e

    return {
        "response": result.response,
        "trace": result.trace,
        "state": result.state,
        "session_id": result.session_id,
    }
