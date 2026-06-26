"""会话相关路由。"""

from fastapi import APIRouter, Depends, status

from app.api.deps import get_session_service
from app.models.session import SessionCreate, SessionDeleted, SessionOut
from app.services.session_service import SessionNotFound, SessionService

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


@router.post("", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
async def create_session(
    body: SessionCreate = SessionCreate(),
    service: SessionService = Depends(get_session_service),
) -> SessionOut:
    return await service.create(body.title)


@router.get("/{session_id}", response_model=SessionOut)
async def get_session(
    session_id: str,
    service: SessionService = Depends(get_session_service),
) -> SessionOut:
    try:
        return await service.get(session_id)
    except SessionNotFound:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail=f"session not found: {session_id}")


@router.delete("/{session_id}", response_model=SessionDeleted)
async def delete_session(
    session_id: str,
    service: SessionService = Depends(get_session_service),
) -> SessionDeleted:
    try:
        return await service.delete(session_id)
    except SessionNotFound:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail=f"session not found: {session_id}")
