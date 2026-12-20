# -*- coding: utf-8 -*-
"""
Подготовка базы при старте: таблицы, недостающие колонки, начальные данные.

Выполняется под advisory-блокировкой PostgreSQL: если приложение запущено в нескольких
процессах (или контейнер перезапустился во время инициализации), только один из них
создаёт схему, остальные ждут. Без блокировки два процесса одновременно делают
create_all и сид и падают на дублях.

Это упрощённая замена миграций. При росте схемы её место занимает Alembic (см. docs/DEPLOY.md).
"""
import logging

from sqlalchemy import text

from . import database, models  # noqa: F401  (models регистрирует таблицы в Base до create_all)
from . import university_seed
from .database import Base
from .schema_sync import sync_schema

logger = logging.getLogger("bootstrap")

_LOCK_ID = 727001  # произвольное число, общее для всех процессов этого приложения


def bootstrap_database() -> None:
    engine = database.engine  # берём в момент вызова: тесты подменяют движок
    use_lock = engine.dialect.name == "postgresql"
    lock_conn = engine.connect() if use_lock else None
    try:
        if lock_conn is not None:
            lock_conn.execute(text("SELECT pg_advisory_lock(:id)"), {"id": _LOCK_ID})
        # create_all НЕ удаляет и не трогает существующие данные
        Base.metadata.create_all(bind=engine)
        # create_all не добавляет колонки в существующие таблицы: это делает sync_schema
        sync_schema(engine, Base)
        with database.session_scope() as db:
            university_seed.run(db)
    finally:
        if lock_conn is not None:
            # Блокировка сессионная, а соединение вернётся в пул: снимаем её явно
            lock_conn.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": _LOCK_ID})
            lock_conn.commit()
            lock_conn.close()
    logger.info("База данных готова")
