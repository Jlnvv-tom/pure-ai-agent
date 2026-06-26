"""messages 集合 CRUD。"""

from datetime import datetime, timezone
from typing import Optional

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.mongo import MESSAGES_COLLECTION
from app.models.message import Role, TokenUsage


class MessageRepo:
    def __init__(self, db: AsyncIOMotorDatabase):
        self._col = db[MESSAGES_COLLECTION]

    async def add(
        self,
        *,
        message_id: str,
        session_id: str,
        role: Role,
        content: str,
        tokens: Optional[TokenUsage] = None,
        truncated: bool = False,
    ) -> dict:
        doc = {
            "message_id": message_id,
            "session_id": session_id,
            "role": role,
            "content": content,
            "tokens": tokens.model_dump() if tokens else None,
            "truncated": truncated,
            "created_at": datetime.now(timezone.utc),
        }
        await self._col.insert_one(doc)
        return doc

    async def list_by_session(
        self,
        session_id: str,
        *,
        limit: Optional[int] = None,
        skip: int = 0,
    ) -> list[dict]:
        """按时间正序返回某会话的消息。

        - limit/skip 用于分页；
        - limit 为 None 时取最近 `limit_count` 条（用于上下文拼装）。
        """
        cursor = (
            self._col.find({"session_id": session_id}, {"_id": 0})
            .sort("created_at", 1)
        )
        if limit is not None:
            cursor = cursor.skip(skip).limit(limit)
        return await cursor.to_list(length=limit)

    async def count_by_session(self, session_id: str) -> int:
        return await self._col.count_documents({"session_id": session_id})

    async def delete_by_session(self, session_id: str) -> int:
        res = await self._col.delete_many({"session_id": session_id})
        return res.deleted_count

    @staticmethod
    def to_public(doc: dict) -> dict:
        tokens = doc.get("tokens")
        return {
            "message_id": doc["message_id"],
            "session_id": doc["session_id"],
            "role": doc["role"],
            "content": doc["content"],
            "tokens": tokens,
            "truncated": doc.get("truncated", False),
            "created_at": doc["created_at"],
        }
