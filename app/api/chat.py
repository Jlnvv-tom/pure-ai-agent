"""对话相关路由：发消息（流式/非流式）+ 历史消息查询。"""

import json
from typing import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Query
from starlette.responses import StreamingResponse

from app.api.deps import get_chat_service
from app.models.message import ChatReply, MessageCreate, MessageListPage
from app.services.chat_service import ChatService, LlmError
from app.services.session_service import SessionNotFound

router = APIRouter(prefix="/api/sessions/{session_id}/messages", tags=["chat"])


@router.post("", response_model=ChatReply)
async def send_message(
    session_id: str,
    body: MessageCreate,
    service: ChatService = Depends(get_chat_service),
):
    """发送消息。

    - `stream=true`（默认）：返回 `text/event-stream`，事件 `token` / `done` / `error`
    - `stream=false`：返回 JSON，含 `reply` 与 `message_id`
    """
    if body.stream:
        return StreamingResponse(
            _sse_stream(service, session_id, body.content),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    try:
        return await service.chat(session_id, body.content)
    except SessionNotFound:
        raise HTTPException(status_code=404, detail=f"session not found: {session_id}")
    except LlmError:
        raise HTTPException(status_code=502, detail="LLM 调用失败")


@router.get("", response_model=MessageListPage)
async def list_messages(
    session_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    service: ChatService = Depends(get_chat_service),
) -> MessageListPage:
    try:
        return await service.list_messages(session_id, page=page, page_size=page_size)
    except SessionNotFound:
        raise HTTPException(status_code=404, detail=f"session not found: {session_id}")


# ---------------------------------------------------------------------------
# SSE 流式生成
# ---------------------------------------------------------------------------
async def _sse_stream(
    service: ChatService, session_id: str, content: str
) -> AsyncIterator[bytes]:
    """将 chat_service.chat_stream 产出的事件 dict 转为 SSE 文本帧。"""
    try:
        async for event in service.chat_stream(session_id, content):
            event_type = event["event"]
            data = json.dumps(event["data"], ensure_ascii=False)
            yield f"event: {event_type}\ndata: {data}\n\n".encode("utf-8")
    except SessionNotFound:
        data = json.dumps({"message": f"session not found: {session_id}"}, ensure_ascii=False)
        yield f"event: error\ndata: {data}\n\n".encode("utf-8")
    except LlmError:
        data = json.dumps({"message": "LLM 调用失败"}, ensure_ascii=False)
        yield f"event: error\ndata: {data}\n\n".encode("utf-8")
