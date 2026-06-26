"""MongoDB 连接管理（Motor 异步驱动）。

提供应用级别的单例 client 与 database，并在初始化时建立必要索引。
"""

from typing import Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("mongo")

_client: Optional[AsyncIOMotorClient] = None
_db: Optional[AsyncIOMotorDatabase] = None

SESSIONS_COLLECTION = "sessions"
MESSAGES_COLLECTION = "messages"


async def init_mongo() -> None:
    """应用启动时调用：建立连接 + 建索引。"""
    global _client, _db
    settings = get_settings()

    _client = AsyncIOMotorClient(
        settings.mongo_uri,
        serverSelectionTimeoutMS=5000,
    )
    # 触发实际连接，失败则 fast-fail
    await _client.admin.command("ping")

    _db = _client[settings.mongo_db_name]

    await _ensure_indexes(_db)
    logger.info(
        "MongoDB 已连接",
        extra={"event": "mongo_connected", "db": settings.mongo_db_name},
    )


async def _ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    await db[SESSIONS_COLLECTION].create_index("session_id", unique=True)
    await db[MESSAGES_COLLECTION].create_index("session_id")
    await db[MESSAGES_COLLECTION].create_index([("session_id", 1), ("created_at", 1)])
    await db[MESSAGES_COLLECTION].create_index("message_id", unique=True)


async def close_mongo() -> None:
    """应用关闭时调用。"""
    global _client, _db
    if _client is not None:
        _client.close()
    _client = None
    _db = None
    logger.info("MongoDB 连接已关闭", extra={"event": "mongo_closed"})


def get_db() -> AsyncIOMotorDatabase:
    """获取当前 database 实例（依赖注入用）。

    未初始化时抛错，避免静默使用空连接。
    """
    if _db is None:
        raise RuntimeError("MongoDB 尚未初始化，请先调用 init_mongo()")
    return _db
