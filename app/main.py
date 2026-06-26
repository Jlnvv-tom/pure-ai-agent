"""FastAPI 应用入口：路由挂载、生命周期、异常处理。"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app.api import chat as chat_router
from app.api import session as session_router
from app.core.config import get_settings
from app.core.logging import get_logger, setup_logging
from app.core.mongo import close_mongo, get_db, init_mongo


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logger = get_logger("app")
    logger.info("应用启动中", extra={"event": "app_starting"})
    await init_mongo()
    logger.info("应用已就绪", extra={"event": "app_ready"})
    yield
    logger.info("应用关闭中", extra={"event": "app_closing"})
    await close_mongo()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="pure-ai",
        description="基于 LangChain + FastAPI + MongoDB 的聊天 Agent 服务",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.include_router(session_router.router)
    app.include_router(chat_router.router)

    @app.get("/", include_in_schema=False)
    async def root():
        return RedirectResponse(url="/docs")

    @app.get("/health", tags=["system"])
    async def health():
        """健康检查：应用存活 + MongoDB 连通性。"""
        db_status = "ok"
        try:
            db = get_db()
            await db.command("ping")
        except Exception:  # noqa: BLE001
            db_status = "error"
        return {
            "status": "ok" if db_status == "ok" else "degraded",
            "db": db_status,
            "env": settings.app_env,
        }

    return app


app = create_app()
