"""会话业务逻辑。"""

import uuid
from typing import Optional

from app.core.logging import get_logger
from app.models.session import SessionDeleted, SessionOut
from app.repositories.message_repo import MessageRepo
from app.repositories.session_repo import SessionRepo

logger = get_logger("session_service")


class SessionNotFound(Exception):
    """会话不存在，由路由层映射为 404。"""

    def __init__(self, session_id: str):
        self.session_id = session_id
        super().__init__(f"session not found: {session_id}")


class SessionService:
    def __init__(self, session_repo: SessionRepo, message_repo: MessageRepo):
        self._sessions = session_repo
        self._messages = message_repo

    async def create(self, title: Optional[str] = None) -> SessionOut:
        session_id = str(uuid.uuid4())
        doc = await self._sessions.create(session_id, title)
        logger.info("会话已创建", extra={"event": "session_created", "session_id": session_id})
        return SessionOut(**SessionRepo.to_public(doc))

    async def get(self, session_id: str) -> SessionOut:
        doc = await self._sessions.get(session_id)
        if not doc:
            raise SessionNotFound(session_id)
        return SessionOut(**SessionRepo.to_public(doc))

    async def ensure_exists(self, session_id: str) -> None:
        if not await self._sessions.exists(session_id):
            raise SessionNotFound(session_id)

    async def delete(self, session_id: str) -> SessionDeleted:
        if not await self._sessions.exists(session_id):
            raise SessionNotFound(session_id)
        messages_deleted = await self._messages.delete_by_session(session_id)
        await self._sessions.delete(session_id)
        logger.info(
            "会话已删除",
            extra={
                "event": "session_deleted",
                "session_id": session_id,
                "tokens": messages_deleted,
            },
        )
        return SessionDeleted(
            session_id=session_id, deleted=True, messages_deleted=messages_deleted
        )
