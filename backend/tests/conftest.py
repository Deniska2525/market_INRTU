# -*- coding: utf-8 -*-
"""Общие фикстуры тестов backend.

ВАЖНО: окружение выставляется ДО импорта app — database.py, auth.py и routers читают его при
импорте. Поэтому блок os.environ стоит выше всех импортов приложения.
"""
import os
import tempfile

_TMP_ROOT = tempfile.mkdtemp(prefix="showcase-tests-")

for _name in (
    "AI_API_KEY", "AI_API_KEY_FILE", "AI_BASE_URL", "AI_MODEL", "AI_FALLBACK_MODELS", "AI_TIMEOUT_SECONDS",
    "SEED_DEMO_USERS", "SEED_ADMIN_PASSWORD", "SEED_USER_PASSWORD", "SUPERUSER_USERNAME",
    "SUPERUSER_EMAIL", "SUPERUSER_PASSWORD", "FRONTEND_URL", "MEDIA_STORAGE", "MAX_IMAGE_MB",
    "SECRET_KEY_FILE", "DATABASE_URL_FILE",
):
    os.environ.pop(_name, None)
os.environ.update({
    "ENV": "development",
    "DATABASE_URL": "sqlite://",
    "SECRET_KEY": "test-secret-key-for-pytest-0123456789abcdef",
    "MEDIA_DIR": os.path.join(_TMP_ROOT, "media"),
    "REFRESH_COOKIE_PATH": "/",       # TestClient ходит без префикса /api
    "COOKIE_SECURE": "false",
    "RATE_LIMIT_STORAGE": "memory://",
    "LOG_LEVEL": "WARNING",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app import auth, clock, database, models  # noqa: E402
from app.main import app  # noqa: E402
from app.rate_limit import limiter  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(32))
JPEG = b"\xff\xd8\xff\xe0" + bytes(range(32))
GIF = b"GIF89a" + bytes(range(32))
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + bytes(range(16))
DEFAULT_PASSWORD = "Passw0rd-test"

# bcrypt с 12 раундами (боевое значение) делает сотни проверок пароля заметно медленными;
# в тестах хватит минимума, схема хеширования остаётся той же
auth.pwd_context.update(bcrypt__default_rounds=4, bcrypt__min_rounds=4)


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch, tmp_path):
    """Каталог медиа во временной папке, без ключа нейросети, rate limiter выключен."""
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.delenv("MEDIA_STORAGE", raising=False)
    limiter.enabled = False
    limiter.reset()
    yield
    limiter.enabled = False


@pytest.fixture
def engine(monkeypatch):
    """Чистая SQLite «в памяти» на каждый тест. StaticPool: все потоки (TestClient, пул
    потоков для media) видят одну и ту же базу."""
    eng = database.make_engine("sqlite://")
    database.Base.metadata.create_all(eng)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    monkeypatch.setattr(database, "engine", eng)
    monkeypatch.setattr(database, "SessionLocal", factory)
    yield eng
    eng.dispose()


@pytest.fixture
def session_factory(engine):
    return database.SessionLocal


@pytest.fixture
def db(session_factory):
    session = session_factory()
    yield session
    session.close()


@pytest.fixture
def client(engine, session_factory):
    """TestClient БЕЗ запуска lifespan: схему и данные тест готовит сам."""
    def _override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[database.get_db] = _override_get_db
    test_client = TestClient(app)  # не как контекстный менеджер: без lifespan
    yield test_client
    test_client.close()
    app.dependency_overrides.clear()


@pytest.fixture
def frozen_clock(monkeypatch):
    """Управляемое время: clock.set(datetime) / clock.advance(timedelta)."""
    from datetime import datetime, timedelta, timezone

    class Clock:
        # старт — настоящее «сейчас»: токены JWT проверяются библиотекой по системным часам
        now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

        def set(self, value):
            self.now = value

        def advance(self, **kwargs):
            self.now += timedelta(**kwargs)

    fake = Clock()
    monkeypatch.setattr(clock, "utcnow", lambda: fake.now)
    return fake


class Factory:
    """Фабрики данных: факультеты, пользователи, карточки, заявки, файлы."""

    def __init__(self, db):
        self.db = db
        self._n = 0
        self._hash = {}

    def _next(self) -> int:
        self._n += 1
        return self._n

    def password_hash(self, password):
        if password not in self._hash:
            self._hash[password] = auth.get_password_hash(password)
        return self._hash[password]

    def faculty(self, name=None, short_name=None, description=None):
        n = self._next()
        obj = models.Faculty(name=name or f"Факультет {n}", short_name=short_name or f"Ф{n}", description=description)
        self.db.add(obj)
        self.db.commit()
        self.db.refresh(obj)
        return obj

    def user(self, role="user", faculty=None, username=None, password=DEFAULT_PASSWORD, **extra):
        n = self._next()
        username = username or f"{role}{n}"
        obj = models.User(
            username=username,
            email=extra.pop("email", f"{username}@example.com"),
            hashed_password=self.password_hash(password),
            full_name=extra.pop("full_name", f"Имя {username}"),
            role=role,
            faculty_id=faculty.id if faculty is not None else extra.pop("faculty_id", None),
            **extra,
        )
        self.db.add(obj)
        self.db.commit()
        self.db.refresh(obj)
        return obj

    def tag(self, name):
        obj = self.db.query(models.Tag).filter_by(name=name).first()
        if obj is None:
            obj = models.Tag(name=name)
            self.db.add(obj)
            self.db.commit()
        return obj

    def card(self, faculty, title=None, status="published", tags=(), author=None, **extra):
        n = self._next()
        obj = models.Card(
            faculty_id=faculty.id,
            title=title or f"Карточка {n}",
            summary=extra.pop("summary", f"Краткое описание {n}"),
            description=extra.pop("description", None),
            status=status,
            readiness=extra.pop("readiness", None),
            gallery=extra.pop("gallery", []),
            author_id=author.id if author is not None else None,
            published_at=extra.pop("published_at", clock.utcnow() if status == "published" else None),
            **extra,
        )
        obj.tags = [self.tag(t) for t in tags]
        self.db.add(obj)
        self.db.commit()
        self.db.refresh(obj)
        return obj

    def inquiry(self, card, **extra):
        n = self._next()
        obj = models.Inquiry(
            card_id=card.id,
            name=extra.pop("name", f"Заказчик {n}"),
            email=extra.pop("email", f"client{n}@example.com"),
            message=extra.pop("message", "Хотим обсудить сотрудничество"),
            **extra,
        )
        self.db.add(obj)
        self.db.commit()
        self.db.refresh(obj)
        return obj

    def media(self, owner=None, kind="image", data=PNG, **extra):
        n = self._next()
        obj = models.MediaFile(
            kind=kind,
            filename=extra.pop("filename", f"pic{n}.png"),
            stored_name=extra.pop("stored_name", f"stored{n}.png"),
            mime_type=extra.pop("mime_type", "image/png"),
            size=len(data) if data else 0,
            owner_id=owner.id if owner is not None else None,
            data=data,
            **extra,
        )
        self.db.add(obj)
        self.db.commit()
        self.db.refresh(obj)
        return obj

    @staticmethod
    def headers(user):
        token = auth.create_access_token({"sub": user.username, "role": user.role})
        return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def make(db):
    return Factory(db)
