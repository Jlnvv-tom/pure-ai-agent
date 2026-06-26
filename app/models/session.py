"""会话相关 Pydantic schema。"""

from datetime import datetime, timezone

from pydantic import BaseModel, Field


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SessionCreate(BaseModel):
    title: str | None = Field(default=None, description="会话标题，可选")


class SessionOut(BaseModel):
    session_id: str
    title: str
    message_count: int = 0
    created_at: datetime
    updated_at: datetime


class SessionDeleted(BaseModel):
    session_id: str
    deleted: bool = True
    messages_deleted: int = 0
