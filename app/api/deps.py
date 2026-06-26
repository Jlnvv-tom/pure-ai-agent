"""依赖注入：DB、Repository、Service、Agent。

使用 lru_cache 保证应用内单例，避免每次请求重建 LangChain model。
"""

from functools import lru_cache

from app.agent.chat_agent import ChatAgent
from app.core.config import get_settings
from app.core.mongo import get_db
from app.repositories.message_repo import MessageRepo
from app.repositories.session_repo import SessionRepo
from app.services.chat_service import ChatService
from app.services.session_service import SessionService


def get_session_repo() -> SessionRepo:
    return SessionRepo(get_db())


def get_message_repo() -> MessageRepo:
    return MessageRepo(get_db())


def get_session_service() -> SessionService:
    return SessionService(get_session_repo(), get_message_repo())


@lru_cache
def _get_agent() -> ChatAgent:
    return ChatAgent()


def get_chat_service() -> ChatService:
    return ChatService(
        agent=_get_agent(),
        session_service=get_session_service(),
        session_repo=get_session_repo(),
        message_repo=get_message_repo(),
    )


# 便于测试覆盖注入
def get_settings_dep():
    return get_settings()
