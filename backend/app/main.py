import logging
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text

from .bootstrap import bootstrap_database
from .config import get_env, is_production
from . import database
from .mcp_tools import mcp
from .rate_limit import limiter
from .routers import admin, ai_search, cards, faculties, inquiries, media, tags, users

logging.basicConfig(
    level=(get_env("LOG_LEVEL", "INFO") or "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Схема и начальные данные готовятся при старте, а не при импорте модуля:
    # импорт (тесты, утилиты) не должен ходить в базу.
    bootstrap_database()
    # ВАЖНО: у FastMCP свой session manager, который обязательно нужно запустить через
    # контекст-менеджер приложения — иначе MCP-эндпоинт отвечает ошибкой
    # "Task group is not initialized" на каждый запрос.
    async with AsyncExitStack() as stack:
        await stack.enter_async_context(mcp.session_manager.run())
        yield


# В production интерактивная документация API закрыта: она подсказывает атакующему все
# эндпоинты и схемы. Локально доступна по /docs.
_docs = None if is_production() else "/docs"
app = FastAPI(
    title="University Showcase API",
    lifespan=lifespan,
    docs_url=_docs,
    redoc_url=None if is_production() else "/redoc",
    openapi_url=None if is_production() else "/openapi.json",
)

# Rate limiting (slowapi): вход, регистрация, заявки и ИИ-поиск (см. rate_limit.py)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS. В штатной схеме (всё за одним доменом, API по /api) он не нужен: запросы однородные.
# Список нужен для разработки и нестандартных схем; FRONTEND_URL принимает несколько адресов
# через запятую.
_origins = [o.strip().rstrip("/") for o in (get_env("FRONTEND_URL") or "").split(",") if o.strip()]
if not is_production():
    _origins += ["http://localhost:5173", "http://localhost"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(users.router)
app.include_router(admin.router)
app.include_router(faculties.router)
app.include_router(tags.router)
app.include_router(cards.router)
app.include_router(inquiries.router)
app.include_router(ai_search.router)
app.include_router(media.router)

# MCP-сервер каталога доступен по /mcp внешним ИИ-агентам (Claude Desktop и т.п.).
# Публичный, только чтение опубликованных карточек.
app.mount("/mcp", mcp.streamable_http_app())


@app.get("/")
def root():
    return {"message": "University Showcase API"}


@app.get("/health")
def health_check():
    """Liveness: процесс жив. Именно по нему Docker решает, перезапускать ли контейнер,
    поэтому база здесь НЕ проверяется: её сбой не лечится перезапуском приложения."""
    return {"status": "healthy"}


@app.get("/ready")
def readiness_check():
    """Readiness: приложение может обслуживать запросы (база отвечает). Для мониторинга."""
    try:
        with database.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        logger.exception("Проверка готовности: база недоступна")
        raise HTTPException(status_code=503, detail="database unavailable")
    return {"status": "ready"}
