"""sessions 集合 CRUD。"""

from datetime import datetime, timezone
from typing import Optional

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.mongo import SESSIONS_COLLECTION

DEFAULT_TITLE = "新对话"


class SessionRepo:
    def __init__(self, db: AsyncIOMotorDatabase):
        self._col = db[SESSIONS_COLLECTION]

    async def create(self, session_id: str, title: Optional[str] = None) -> dict:
        now = datetime.now(timezone.utc)
        doc = {
            "session_id": session_id,
            "title": title or DEFAULT_TITLE,
            "message_count": 0,
            "created_at": now,
            "updated_at": now,
        }
        await self._col.insert_one(doc)
        return doc

    async def get(self, session_id: str) -> Optional[dict]:
        return await self._col.find_one({"session_id": session_id})

    async def exists(self, session_id: str) -> bool:
        return await self._col.find_one({"session_id": session_id}, {"_id": 1}) is not None

    async def delete(self, session_id: str) -> bool:
        res = await self._col.delete_one({"session_id": session_id})
        return res.deleted_count > 0

    async def touch(self, session_id: str, *, increment_messages: int = 0) -> None:
        """更新会话的 updated_at 与消息计数。"""
        now = datetime.now(timezone.utc)
        update: dict = {"$set": {"updated_at": now}}
        if increment_messages:
            update["$inc"] = {"message_count": increment_messages}
        await self._col.update_one({"session_id": session_id}, update)

    @staticmethod
    def to_public(doc: dict) -> dict:
        """剥离内部字段，转换为对外结构。"""
        return {
            "session_id": doc["session_id"],
            "title": doc.get("title", DEFAULT_TITLE),
            "message_count": doc.get("message_count", 0),
            "created_at": doc["created_at"],
            "updated_at": doc["updated_at"],
        }

    async def list_all(self, limit: int = 50) -> list[dict]:
        cursor = self._col.find({}, {"_id": 0}).sort("updated_at", -1).limit(limit)
        return await cursor.to_list(length=limit)
