"""会话 CRUD 测试。"""

import pytest

pytestmark = pytest.mark.asyncio


async def test_create_session_returns_id(session_service):
    out = await session_service.create("测试会话")
    assert out.session_id
    assert out.title == "测试会话"
    assert out.message_count == 0


async def test_create_session_default_title(session_service):
    out = await session_service.create(None)
    assert out.title == "新对话"


async def test_get_existing_session(session_service):
    created = await session_service.create("hi")
    got = await session_service.get(created.session_id)
    assert got.session_id == created.session_id
    assert got.title == "hi"


async def test_get_nonexistent_raises(session_service):
    from app.services.session_service import SessionNotFound

    with pytest.raises(SessionNotFound):
        await session_service.get("not-exist")


async def test_ensure_exists_raises_for_missing(session_service):
    from app.services.session_service import SessionNotFound

    with pytest.raises(SessionNotFound):
        await session_service.ensure_exists("missing")


async def test_delete_session_cascades_messages(session_service, fake_db):
    created = await session_service.create("to-delete")
    # 手动塞两条消息
    from app.repositories.message_repo import MessageRepo

    repo = MessageRepo(fake_db)
    await repo.add(message_id="m1", session_id=created.session_id, role="user", content="a")
    await repo.add(message_id="m2", session_id=created.session_id, role="assistant", content="b")

    result = await session_service.delete(created.session_id)
    assert result.deleted is True
    assert result.messages_deleted == 2

    # 再查应 404
    from app.services.session_service import SessionNotFound

    with pytest.raises(SessionNotFound):
        await session_service.get(created.session_id)


async def test_delete_nonexistent_raises(session_service):
    from app.services.session_service import SessionNotFound

    with pytest.raises(SessionNotFound):
        await session_service.delete("missing")
