from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import build_database_url

# Подключение собирается из окружения (см. config.build_database_url): никаких секретов в коде.
DATABASE_URL = build_database_url()

# pool_pre_ping: после рестарта БД «мёртвые» соединения из пула отбрасываются, а не дают 500.
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
