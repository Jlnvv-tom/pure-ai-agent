"""pytest 公共夹具。

策略：
- 用 monkeypatch 注入一个 mock Settings（绕过 LLM_API_KEY 必填校验）
- 用 FakeMongo（内存版）替换 get_db，避免真实 Mongo
- 用 FakeChatAgent 模拟流式与非流式输出，避免真实 LLM
"""

from typing import Iterator, Optional

import pytest
from langchain_core.messages import AIMessageChunk, BaseMessage

from app.agent.chat_agent import ChatAgent
from app.core import mongo as mongo_module
from app.core.config import Settings
from app.repositories.message_repo import MessageRepo
from app.repositories.session_repo import SessionRepo
from app.services.chat_service import ChatService
from app.services.session_service import SessionService


class FakeChatAgent(ChatAgent):
    """模拟 Agent：不调用真实 LLM，按预设回复输出。"""

    def __init__(
        self,
        reply: str = "模拟回复",
        chunks: Optional[list[str]] = None,
        raise_on_invoke: bool = False,
    ):
        self._reply = reply
        self._chunks = chunks or list(reply)
        self._raise = raise_on_invoke
        # 不调用父类 __init__，避免构建真实 model

    def invoke(self, messages: list[BaseMessage]):
        if self._raise:
            raise RuntimeError("mock llm invoke failed")
        return self._reply, {"prompt": 10, "completion": 5}

    def stream(self, messages: list[BaseMessage]) -> Iterator[AIMessageChunk]:
        if self._raise:
            raise RuntimeError("mock llm stream failed")
        for piece in self._chunks:
            yield AIMessageChunk(content=piece)


class _FakeCursor:
    def __init__(self, items: list[dict]):
        self._items = items

    def sort(self, field: str, direction: int) -> "_FakeCursor":
        self._items.sort(key=lambda d: d.get(field), reverse=(direction == -1))
        return self

    def skip(self, n: int) -> "_FakeCursor":
        self._items = self._items[n:]
        return self

    def limit(self, n: int) -> "_FakeCursor":
        self._items = self._items[:n]
        return self

    async def to_list(self, length: Optional[int] = None) -> list[dict]:
        return list(self._items)


class _DeleteResult:
    def __init__(self, count: int):
        self.deleted_count = count


class _FakeCollection:
    def __init__(self, store: list[dict]):
        self._store = store

    def _match(self, q: dict) -> list[dict]:
        return [d for d in self._store if all(d.get(k) == v for k, v in q.items())]

    async def insert_one(self, doc: dict):
        self._store.append(doc)

    async def find_one(self, q: dict, projection=None):
        return self._match(q)[0] if self._match(q) else None

    async def delete_one(self, q: dict) -> _DeleteResult:
        before = len(self._store)
        self._store[:] = [d for d in self._store if not all(d.get(k) == v for k, v in q.items())]
        return _DeleteResult(before - len(self._store))

    async def delete_many(self, q: dict) -> _DeleteResult:
        before = len(self._store)
        self._store[:] = [d for d in self._store if not all(d.get(k) == v for k, v in q.items())]
        return _DeleteResult(before - len(self._store))

    async def count_documents(self, q: dict) -> int:
        return len(self._match(q))

    async def update_one(self, q: dict, update: dict):
        for d in self._match(q):
            if "$set" in update:
                d.update(update["$set"])
            if "$inc" in update:
                for k, v in update["$inc"].items():
                    d[k] = d.get(k, 0) + v

    async def create_index(self, *a, **kw):
        return None

    def find(self, q: dict, projection=None) -> _FakeCursor:
        return _FakeCursor(self._match(q))


class FakeMongo:
    """极简内存版 DB：用 dict 模拟两个集合。"""

    def __init__(self):
        self._collections: dict[str, list[dict]] = {}

    def __getitem__(self, name: str) -> _FakeCollection:
        if name not in self._collections:
            self._collections[name] = []
        return _FakeCollection(self._collections[name])


@pytest.fixture(autouse=True)
def _override_settings(monkeypatch):
    """注入测试用 Settings，绕过必填校验。"""
    fake = Settings(
        llm_api_key="test-key",
        llm_model="test-model",
        max_history_messages=20,
        system_prompt="",
    )
    from app.core import config

    original_get_settings = config.get_settings
    original_get_settings.cache_clear()
    monkeypatch.setattr(config, "get_settings", lambda: fake)
    from app.core import mongo, logging as app_logging

    monkeypatch.setattr(mongo, "get_settings", lambda: fake)
    monkeypatch.setattr(app_logging, "get_settings", lambda: fake)
    yield
    original_get_settings.cache_clear()


@pytest.fixture
def fake_db(monkeypatch) -> FakeMongo:
    """用 FakeMongo 替换 get_db。"""
    fake = FakeMongo()

    def _get_db():
        return fake

    monkeypatch.setattr(mongo_module, "get_db", _get_db)
    return fake


@pytest.fixture
def session_service(fake_db) -> SessionService:
    return SessionService(SessionRepo(fake_db), MessageRepo(fake_db))


@pytest.fixture
def chat_service_factory(fake_db):
    """工厂：可注入自定义 FakeChatAgent。"""

    def _make(agent: FakeChatAgent) -> ChatService:
        session_service = SessionService(SessionRepo(fake_db), MessageRepo(fake_db))
        return ChatService(
            agent=agent,
            session_service=session_service,
            session_repo=SessionRepo(fake_db),
            message_repo=MessageRepo(fake_db),
        )

    return _make
