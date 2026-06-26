"""对话编排：取历史 -> 调 Agent -> 落库。

核心流程（见设计文档 4.5）：
1. 校验 session_id 存在，不存在返回 404
2. 写入 user 消息到 messages，更新 session 计数
3. 读取该 session 最近 N 条历史（含本轮 user），按时间正序
4. 转换为 LangChain 消息列表，前置 SystemMessage
5. 调用 ChatModel（流式 / 非流式）
6. 写入 assistant 消息（含 token 用量），更新 session 计数
7. 返回结果

> user 消息在调 LLM 前落库，保证即便 LLM 失败用户输入也不丢失。
> assistant 消息拿到完整回复后落库；流式中途断开时以已累积内容落库并标记 truncated。
"""

import time
import uuid
from typing import AsyncIterator, Optional

from app.agent.chat_agent import ChatAgent
from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.message import ChatReply, MessageOut, MessageListPage, TokenUsage
from app.repositories.message_repo import MessageRepo
from app.repositories.session_repo import SessionRepo
from app.services.session_service import SessionNotFound, SessionService

logger = get_logger("chat_service")


class ChatService:
    def __init__(
        self,
        agent: ChatAgent,
        session_service: SessionService,
        session_repo: SessionRepo,
        message_repo: MessageRepo,
    ):
        self._agent = agent
        self._session_service = session_service
        self._sessions = session_repo
        self._messages = message_repo
        self._settings = get_settings()

    # ------------------------------------------------------------------
    # 非流式对话
    # ------------------------------------------------------------------
    async def chat(self, session_id: str, content: str) -> ChatReply:
        await self._session_service.ensure_exists(session_id)

        await self._persist_message(session_id, role="user", content=content)
        history = await self._load_history(session_id)

        started = time.perf_counter()
        try:
            messages = self._agent.build_messages(history, self._settings.system_prompt)
            reply_text, usage = self._agent.invoke(messages)
        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "LLM 调用失败",
                extra={"event": "llm_invoke_failed", "session_id": session_id},
            )
            raise LlmError("LLM 调用失败") from exc

        assistant_msg = await self._persist_message(
            session_id,
            role="assistant",
            content=reply_text,
            tokens=TokenUsage(**usage) if usage else None,
        )
        await self._sessions.touch(session_id, increment_messages=1)

        logger.info(
            "对话完成",
            extra={
                "event": "chat_completed",
                "session_id": session_id,
                "duration_ms": int((time.perf_counter() - started) * 1000),
                "tokens": (usage or {}).get("completion", 0),
            },
        )
        return ChatReply(
            message_id=assistant_msg["message_id"],
            reply=reply_text,
            tokens=TokenUsage(**usage) if usage else TokenUsage(),
        )

    # ------------------------------------------------------------------
    # 流式对话（SSE 事件）
    # ------------------------------------------------------------------
    async def chat_stream(self, session_id: str, content: str) -> AsyncIterator[dict]:
        """产出 SSE 事件 dict：{"event": ..., "data": ...}。

        event 取值：token / done / error
        """
        await self._session_service.ensure_exists(session_id)

        await self._persist_message(session_id, role="user", content=content)
        history = await self._load_history(session_id)

        started = time.perf_counter()
        accumulated: list[str] = []
        truncated = False
        usage: Optional[dict] = None

        try:
            messages = self._agent.build_messages(history, self._settings.system_prompt)
            for chunk in self._agent.stream(messages):
                piece = _extract_chunk_text(chunk)
                if piece:
                    accumulated.append(piece)
                    yield {"event": "token", "data": {"content": piece}}
                # 尝试从 chunk 提取 usage（部分 provider 在末块返回）
                chunk_usage = _extract_usage(chunk)
                if chunk_usage:
                    usage = chunk_usage
        except Exception as exc:  # noqa: BLE001
            truncated = True
            logger.exception(
                "LLM 流式调用中断",
                extra={"event": "llm_stream_failed", "session_id": session_id},
            )
            yield {"event": "error", "data": {"message": "LLM 调用失败", "detail": str(exc)}}
            # 落库已累积的部分回复
            partial = "".join(accumulated)
            if partial:
                await self._persist_message(
                    session_id,
                    role="assistant",
                    content=partial,
                    tokens=TokenUsage(**usage) if usage else None,
                    truncated=truncated,
                )
                await self._sessions.touch(session_id, increment_messages=1)
            return

        reply_text = "".join(accumulated)
        assistant_msg = await self._persist_message(
            session_id,
            role="assistant",
            content=reply_text,
            tokens=TokenUsage(**usage) if usage else None,
        )
        await self._sessions.touch(session_id, increment_messages=1)

        logger.info(
            "流式对话完成",
            extra={
                "event": "chat_stream_completed",
                "session_id": session_id,
                "duration_ms": int((time.perf_counter() - started) * 1000),
                "tokens": (usage or {}).get("completion", 0),
            },
        )
        yield {
            "event": "done",
            "data": {
                "message_id": assistant_msg["message_id"],
                "tokens": usage or {"prompt": 0, "completion": 0},
            },
        }

    # ------------------------------------------------------------------
    # 历史消息查询
    # ------------------------------------------------------------------
    async def list_messages(
        self, session_id: str, page: int = 1, page_size: int = 50
    ) -> MessageListPage:
        await self._session_service.ensure_exists(session_id)
        page = max(page, 1)
        page_size = max(min(page_size, 200), 1)
        skip = (page - 1) * page_size

        total = await self._messages.count_by_session(session_id)
        docs = await self._messages.list_by_session(
            session_id, limit=page_size, skip=skip
        )
        return MessageListPage(
            session_id=session_id,
            page=page,
            page_size=page_size,
            total=total,
            messages=[MessageOut(**MessageRepo.to_public(d)) for d in docs],
        )

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------
    async def _persist_message(
        self,
        session_id: str,
        *,
        role: str,
        content: str,
        tokens: Optional[TokenUsage] = None,
        truncated: bool = False,
    ) -> dict:
        message_id = str(uuid.uuid4())
        doc = await self._messages.add(
            message_id=message_id,
            session_id=session_id,
            role=role,
            content=content,
            tokens=tokens,
            truncated=truncated,
        )
        # user 消息也要更新会话计数与时间
        await self._sessions.touch(session_id, increment_messages=1)
        return doc

    async def _load_history(self, session_id: str) -> list[dict]:
        """读取最近 N 条历史（含本轮 user），按时间正序，供 LLM 上下文。"""
        n = self._settings.max_history_messages
        docs = await self._messages.list_by_session(session_id, limit=n)
        # list_by_session 已按 created_at 正序；若超过 N 条则取最后 N 条
        if len(docs) > n:
            docs = docs[-n:]
        return [
            {"role": d["role"], "content": d["content"]}
            for d in docs
            if d.get("content")
        ]


class LlmError(Exception):
    """LLM 调用失败，由路由层映射为 502。"""


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def _extract_chunk_text(chunk) -> str:
    content = getattr(chunk, "content", None)
    if isinstance(content, str):
        return content
    return ""


def _extract_usage(chunk) -> Optional[dict]:
    meta = getattr(chunk, "usage_metadata", None) or {}
    if meta:
        return {
            "prompt": int(meta.get("input_tokens", 0)),
            "completion": int(meta.get("output_tokens", 0)),
        }
    resp_meta = getattr(chunk, "response_metadata", {}) or {}
    usage = resp_meta.get("token_usage") or resp_meta.get("usage") or {}
    if usage:
        return {
            "prompt": int(usage.get("prompt_tokens", usage.get("input_tokens", 0))),
            "completion": int(usage.get("completion_tokens", usage.get("output_tokens", 0))),
        }
    return None
