import json
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from backend.agent import get_session_messages, reset_session, stream_agent_turn
from backend.routes.api import get_current_user

router = APIRouter(prefix="/api/chat")


class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None


class ResetRequest(BaseModel):
    session_id: str


@router.post("")
async def api_chat_stream(
    body: ChatRequest,
    user: dict[str, Any] = Depends(get_current_user),
):
    """Streaming SSE chat endpoint (G1) with visible tool calls & shield badges."""
    async def event_stream():
        try:
            async for event in stream_agent_turn(
                user=user,
                message=body.message,
                session_id=body.session_id,
            ):
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/sessions/{session_id}")
def api_get_session(
    session_id: str,
    user: dict[str, Any] = Depends(get_current_user),
):
    return {"session_id": session_id, "messages": get_session_messages(user["id"], session_id)}


@router.post("/reset")
def api_reset_session(
    body: ResetRequest,
    user: dict[str, Any] = Depends(get_current_user),
):
    reset_session(user["id"], body.session_id)
    return {"ok": True}
