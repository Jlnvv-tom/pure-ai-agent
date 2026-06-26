"""对话核心流程测试（mock LLM）。"""

import pytest

from app.repositories.message_repo import MessageRepo
from app.repositories.session_repo import SessionRepo
from app.services.chat_service import LlmError
from app.services.session_service import SessionNotFound, SessionService
from tests.conftest import FakeChatAgent

pytestmark = pytest.mark.asyncio


def _session_service(fake_db) -> SessionService:
    return SessionService(SessionRepo(fake_db), MessageRepo(fake_db))


async def test_chat_non_stream_persists_both_messages(chat_service_factory, fake_db):
    agent = FakeChatAgent(reply="你好！我是助手。")
    service = chat_service_factory(agent)
    created = await _session_service(fake_db).create("c1")

    reply = await service.chat(created.session_id, "你好")

    assert reply.reply == "你好！我是助手。"
    assert reply.message_id
    assert reply.tokens.prompt == 10
    assert reply.tokens.completion == 5

    messages = await service._messages.list_by_session(created.session_id)
    assert len(messages) == 2
    assert messages[0]["role"] == "user"
    assert messages[0]["content"] == "你好"
    assert messages[1]["role"] == "assistant"
    assert messages[1]["content"] == "你好！我是助手。"


async def test_chat_missing_session_raises(chat_service_factory, fake_db):
    service = chat_service_factory(FakeChatAgent(reply="x"))
    with pytest.raises(SessionNotFound):
        await service.chat("missing-session", "hi")


async def test_chat_llm_failure_raises_llm_error(chat_service_factory, fake_db):
    service = chat_service_factory(FakeChatAgent(raise_on_invoke=True))
    created = await _session_service(fake_db).create("c2")

    with pytest.raises(LlmError):
        await service.chat(created.session_id, "hi")

    # user 消息应仍已落库
    messages = await service._messages.list_by_session(created.session_id)
    assert len(messages) == 1
    assert messages[0]["role"] == "user"


async def test_chat_stream_emits_token_and_done(chat_service_factory, fake_db):
    agent = FakeChatAgent(reply="abc", chunks=["a", "b", "c"])
    service = chat_service_factory(agent)
    created = await _session_service(fake_db).create("c3")

    events = []
    async for ev in service.chat_stream(created.session_id, "hi"):
        events.append(ev)

    token_events = [e for e in events if e["event"] == "token"]
    done_events = [e for e in events if e["event"] == "done"]
    assert [e["data"]["content"] for e in token_events] == ["a", "b", "c"]
    assert len(done_events) == 1
    assert done_events[0]["data"]["message_id"]

    messages = await service._messages.list_by_session(created.session_id)
    assert len(messages) == 2
    assert messages[1]["content"] == "abc"


async def test_chat_stream_error_persists_user_message(chat_service_factory, fake_db):
    # FakeChatAgent 在 stream 入口即抛错，无累积内容
    service = chat_service_factory(FakeChatAgent(raise_on_invoke=True))
    created = await _session_service(fake_db).create("c4")

    events = []
    async for ev in service.chat_stream(created.session_id, "hi"):
        events.append(ev)

    assert any(e["event"] == "error" for e in events)
    messages = await service._messages.list_by_session(created.session_id)
    assert len(messages) == 1
    assert messages[0]["role"] == "user"


async def test_multi_turn_history_assembled(chat_service_factory, fake_db):
    """多轮对话应把历史拼进上下文。"""
    agent = FakeChatAgent(reply="第二轮回复")
    service = chat_service_factory(agent)
    created = await _session_service(fake_db).create("c5")

    await service.chat(created.session_id, "第一轮")

    captured: list = []
    orig_build = agent.build_messages

    def spy(history, system_prompt=""):
        msgs = orig_build(history, system_prompt)
        captured.append(list(history))
        return msgs

    agent.build_messages = spy  # type: ignore[assignment]

    await service.chat(created.session_id, "第二轮")

    history = captured[-1]
    roles = [h["role"] for h in history]
    assert roles == ["user", "assistant", "user"]
    assert history[-1]["content"] == "第二轮"


async def test_list_messages_pagination(chat_service_factory, fake_db):
    service = chat_service_factory(FakeChatAgent(reply="r"))
    created = await _session_service(fake_db).create("c6")

    for i in range(3):
        await service.chat(created.session_id, f"q{i}")

    page1 = await service.list_messages(created.session_id, page=1, page_size=4)
    assert page1.total == 6
    assert len(page1.messages) == 4
    assert page1.messages[0].role == "user"
    assert page1.messages[0].content == "q0"

    page2 = await service.list_messages(created.session_id, page=2, page_size=4)
    assert len(page2.messages) == 2
