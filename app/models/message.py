"""消息相关 Pydantic schema。"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Role = Literal["user", "assistant"]


class TokenUsage(BaseModel):
    prompt: int = 0
    completion: int = 0


class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1, description="消息内容，不能为空")
    stream: bool = Field(default=True, description="是否流式返回")


class MessageOut(BaseModel):
    message_id: str
    session_id: str
    role: Role
    content: str
    tokens: TokenUsage | None = None
    truncated: bool = False
    created_at: datetime


class MessageListPage(BaseModel):
    session_id: str
    page: int
    page_size: int
    total: int
    messages: list[MessageOut]


class ChatReply(BaseModel):
    """非流式对话响应。"""

    message_id: str
    reply: str
    tokens: TokenUsage
