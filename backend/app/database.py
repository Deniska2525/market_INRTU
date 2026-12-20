from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import StaticPool

from .config import build_database_url


def make_engine(url: str):
    """Движок под адрес базы. SQLite (тесты, локальные проверки) работает из нескольких потоков,
    а база «в памяти» живёт, пока жив единственный пул — поэтому StaticPool."""
    if url.startswith("sqlite"):
        kwargs = {"connect_args": {"check_same_thread": False}}
        if ":memory:" in url or url in ("sqlite://", "sqlite:///"):
            kwargs["poolclass"] = StaticPool
        return create_engine(url, **kwargs)
    # pool_pre_ping: после рестарта БД «мёртвые» соединения из пула отбрасываются, а не дают 500.
    return create_engine(url, pool_pre_ping=True)


# Подключение собирается из окружения (см. config.build_database_url): никаких секретов в коде.
DATABASE_URL = build_database_url()
engine = make_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope():
    """Сессия вне запроса (фоновые потоки, MCP-инструменты, старт приложения).

    SessionLocal ищется в момент вызова, а не при импорте: так тесты подменяют фабрику
    одной строкой, а код не держит собственных копий.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
