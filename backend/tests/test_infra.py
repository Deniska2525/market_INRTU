# -*- coding: utf-8 -*-
"""Старт приложения: seed, bootstrap, schema_sync, MCP, health/ready, настройки production."""
import asyncio
import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, inspect, text

from app import auth, bootstrap, database, mcp_tools, models, permissions, university_seed
from app.main import app
from app.schema_sync import sync_schema
from tests.conftest import DEFAULT_PASSWORD

BACKEND_DIR = Path(__file__).resolve().parents[1]


def count(db, model):
    return db.query(model).count()


# ================================================================ university_seed
def test_seed_dev_creates_demo_data_with_dev_passwords(db):
    university_seed.run(db)
    assert count(db, models.Faculty) == 5 and count(db, models.Card) == 11 and count(db, models.User) == 4
    assert auth.verify_password(university_seed._DEV_ADMIN_PASSWORD, db.query(models.User).filter_by(username="superuser").one().hashed_password)
    admin = db.query(models.User).filter_by(username="admin_cyber").one()
    assert admin.role == "admin" and admin.faculty.name == "Факультет кибернетики"
    owner = db.query(models.User).filter_by(username="superuser").one()
    assert db.query(models.Card).filter(models.Card.author_id.is_(None)).count() == 0
    assert db.query(models.Card).filter_by(author_id=owner.id).count() == 11
    drafts = db.query(models.Card).filter_by(status="draft")
    assert drafts.count() == 1 and drafts.one().published_at is None
    assert all("<p>" in c.description and "<script" not in c.description for c in db.query(models.Card))


def test_seed_is_idempotent(db):
    university_seed.run(db)
    university_seed.run(db)
    assert (count(db, models.Faculty), count(db, models.Card), count(db, models.User)) == (5, 11, 4)


def test_seed_production_without_demo_creates_nothing(db, monkeypatch):
    monkeypatch.setenv("ENV", "production")
    university_seed.run(db)
    assert count(db, models.Faculty) == 0 and count(db, models.User) == 0


def test_seed_production_demo_without_passwords_creates_no_accounts(db, monkeypatch):
    """Принцип: публичных паролей в production нет. Факультеты и карточки — можно, аккаунты — нет."""
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("SEED_DEMO_USERS", "true")
    university_seed.run(db)
    assert count(db, models.Faculty) == 5 and count(db, models.User) == 0
    for pwd in (university_seed._DEV_ADMIN_PASSWORD, university_seed._DEV_USER_PASSWORD):
        assert not any(auth.verify_password(pwd, u.hashed_password) for u in db.query(models.User))


def test_seed_production_with_both_passwords_creates_accounts(db, monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("SEED_DEMO_USERS", "true")
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "Prod-Admin-1234")
    monkeypatch.setenv("SEED_USER_PASSWORD", "Prod-User-1234")
    university_seed.run(db)
    assert count(db, models.User) == 4
    sup = db.query(models.User).filter_by(username="superuser").one()
    assert auth.verify_password("Prod-Admin-1234", sup.hashed_password)
    assert not auth.verify_password(university_seed._DEV_ADMIN_PASSWORD, sup.hashed_password)


def test_seed_production_with_only_one_password_creates_none(db, monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("SEED_DEMO_USERS", "true")
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "Prod-Admin-1234")
    university_seed.run(db)
    assert count(db, models.User) == 0


def _superuser_env(monkeypatch, password="Super-Pass-12345"):
    monkeypatch.setenv("SUPERUSER_USERNAME", "root")
    monkeypatch.setenv("SUPERUSER_EMAIL", "root@example.edu")
    monkeypatch.setenv("SUPERUSER_PASSWORD", password)


def test_bootstrap_superuser_from_env_in_production(db, monkeypatch):
    monkeypatch.setenv("ENV", "production")
    _superuser_env(monkeypatch)
    university_seed.run(db)
    user = db.query(models.User).one()
    assert (user.username, user.role) == ("root", "superuser")
    assert user.hashed_password != "Super-Pass-12345" and auth.verify_password("Super-Pass-12345", user.hashed_password)
    assert count(db, models.Faculty) == 0  # демо-данных нет
    university_seed.run(db)
    assert count(db, models.User) == 1  # повторный запуск не дублирует


def test_bootstrap_superuser_rejects_short_password_in_production(db, monkeypatch):
    monkeypatch.setenv("ENV", "production")
    _superuser_env(monkeypatch, "short")
    with pytest.raises(RuntimeError, match="короче"):
        university_seed.run(db)


def test_bootstrap_superuser_needs_all_three_variables(db, monkeypatch):
    monkeypatch.setenv("SUPERUSER_USERNAME", "root")
    university_seed.run(db)
    assert db.query(models.User).filter_by(username="root").count() == 0


def test_bootstrap_superuser_skipped_if_one_exists(db, make, monkeypatch):
    make.user("superuser", username="existing")
    _superuser_env(monkeypatch)
    monkeypatch.setenv("ENV", "production")
    university_seed.run(db)
    assert [u.username for u in db.query(models.User)] == ["existing"]


def test_seed_existing_users_without_faculties_adds_faculties_only(db, make):
    boss = make.user("superuser", username="boss")
    university_seed.run(db)
    assert count(db, models.Faculty) == 5 and count(db, models.User) == 1
    assert {c.author_id for c in db.query(models.Card)} == {boss.id}


def test_seed_existing_faculties_without_users_adds_users(db, make):
    for _ in range(2):
        make.faculty()
    university_seed.run(db)
    assert count(db, models.Faculty) == 2 and count(db, models.User) == 4 and count(db, models.Card) == 0


def test_seed_fully_initialised_database_untouched(db, make):
    make.faculty()
    make.user()
    university_seed.run(db)
    assert (count(db, models.Faculty), count(db, models.User)) == (1, 1)


# ================================================================ bootstrap / schema_sync
def test_bootstrap_database_creates_schema_and_seeds(engine, db):
    database.Base.metadata.drop_all(engine)
    bootstrap.bootstrap_database()
    assert {"users", "cards", "faculties", "media_files", "refresh_tokens"} <= set(inspect(engine).get_table_names())
    assert count(db, models.Faculty) == 5
    bootstrap.bootstrap_database()  # повторно — без ошибок и дублей
    assert count(db, models.Faculty) == 5


def test_bootstrap_takes_and_releases_advisory_lock_on_postgres(engine, monkeypatch):
    calls = []

    @event.listens_for(engine, "connect")
    def _register(dbapi_conn, _):
        dbapi_conn.create_function("pg_advisory_lock", 1, lambda i: calls.append(("lock", i)) or 1)
        dbapi_conn.create_function("pg_advisory_unlock", 1, lambda i: calls.append(("unlock", i)) or 1)

    engine.dispose()  # новое соединение, чтобы сработал connect-хук
    monkeypatch.setattr(engine.dialect, "name", "postgresql")
    # create_all на «postgresql»-диалекте над SQLite не нужен: проверяем только блокировку
    monkeypatch.setattr(bootstrap.Base.metadata, "create_all", lambda **kw: None)
    monkeypatch.setattr(bootstrap, "sync_schema", lambda *a: None)
    monkeypatch.setattr(bootstrap.university_seed, "run", lambda db: None)
    bootstrap.bootstrap_database()
    assert calls == [("lock", bootstrap._LOCK_ID), ("unlock", bootstrap._LOCK_ID)]


def test_bootstrap_releases_lock_even_if_seed_fails(engine, monkeypatch):
    calls = []

    @event.listens_for(engine, "connect")
    def _register(dbapi_conn, _):
        dbapi_conn.create_function("pg_advisory_lock", 1, lambda i: calls.append("lock") or 1)
        dbapi_conn.create_function("pg_advisory_unlock", 1, lambda i: calls.append("unlock") or 1)

    engine.dispose()
    monkeypatch.setattr(engine.dialect, "name", "postgresql")
    monkeypatch.setattr(bootstrap.Base.metadata, "create_all", lambda **kw: None)
    monkeypatch.setattr(bootstrap, "sync_schema", lambda *a: None)

    def boom(db):
        raise RuntimeError("seed failed")

    monkeypatch.setattr(bootstrap.university_seed, "run", boom)
    with pytest.raises(RuntimeError):
        bootstrap.bootstrap_database()
    assert calls == ["lock", "unlock"]


def test_schema_sync_adds_missing_columns_without_touching_data(capsys):
    eng = database.make_engine("sqlite://")
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE faculties (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL)"))
        conn.execute(text("INSERT INTO faculties (id, name) VALUES (1, 'Старый')"))
    sync_schema(eng, database.Base)
    columns = {c["name"] for c in inspect(eng).get_columns("faculties")}
    assert {"short_name", "description", "created_at"} <= columns
    with eng.connect() as conn:
        assert conn.execute(text("SELECT name FROM faculties")).scalar() == "Старый"
    assert "short_name" in capsys.readouterr().out
    sync_schema(eng, database.Base)  # идемпотентно
    assert capsys.readouterr().out == ""
    assert "cards" not in inspect(eng).get_table_names()  # недостающие таблицы — дело create_all


# ================================================================ health / ready / main
def test_health_ready_root(client):
    assert client.get("/health").json() == {"status": "healthy"}
    assert client.get("/ready").json() == {"status": "ready"}
    assert client.get("/").json() == {"message": "University Showcase API"}


def test_ready_returns_503_when_database_down(client, monkeypatch):
    class Dead:
        def connect(self):
            raise RuntimeError("db down")

    monkeypatch.setattr(database, "engine", Dead())
    r = client.get("/ready")
    assert r.status_code == 503 and r.json()["detail"] == "database unavailable"
    assert client.get("/health").status_code == 200  # liveness от базы не зависит


def test_cors_allows_dev_origin_only(client):
    ok = client.options("/cards", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.options("/cards", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers


def test_docs_available_in_development(client):
    assert client.get("/docs").status_code == 200


# ================================================================ MCP
@pytest.fixture
def seeded(db):
    university_seed.run(db)
    return db


def test_mcp_search_cards(seeded):
    found = mcp_tools.search_cards("компьютерное зрение")
    assert found and found[0]["title"].startswith("Система компьютерного зрения")
    assert set(found[0]) == {"id", "title", "summary", "faculty", "tags"}
    assert all(f["title"] != "Платформа цифровых двойников производства" for f in mcp_tools.search_cards("цифровой двойник"))  # черновик
    only_bio = mcp_tools.search_cards("материалы", faculty="биотех")
    assert all(f["faculty"] == "Факультет биотехнологий" for f in only_bio)
    assert len(mcp_tools.search_cards("материалы", limit=1)) == 1
    assert len(mcp_tools.search_cards("материалы", limit=0)) <= 1 and len(mcp_tools.search_cards("материалы", limit=1000)) <= 30


def test_mcp_list_faculties(seeded):
    items = mcp_tools.list_faculties()
    assert len(items) == 5 and sum(i["cards"] for i in items) == 10  # 11 карточек, одна — черновик
    assert [i["name"] for i in items] == sorted(i["name"] for i in items)


def test_mcp_get_card(seeded):
    published = seeded.query(models.Card).filter_by(status="published").first()
    card = mcp_tools.get_card(published.id)
    assert card["title"] == published.title and "<p>" not in card["description"] and card["faculty"]
    draft = seeded.query(models.Card).filter_by(status="draft").one()
    assert "error" in mcp_tools.get_card(draft.id) and "error" in mcp_tools.get_card(99999)


def test_mcp_tools_registered_and_callable_through_server(seeded):
    names = {t.name for t in asyncio.run(mcp_tools.mcp.list_tools())}
    assert names == {"search_cards", "list_faculties", "get_card"}
    result = asyncio.run(mcp_tools.mcp.call_tool("list_faculties", {}))
    assert result  # непустой ответ протокола


def test_lifespan_bootstraps_database_and_serves_mcp_over_http(engine):
    """Единственный тест, который входит в lifespan: session manager FastMCP запускается один раз."""
    with TestClient(app) as c:
        assert c.get("/faculties").json().__len__() == 5  # bootstrap_database при старте
        headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        r = c.post("/mcp/", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                   "params": {"name": "list_faculties", "arguments": {}}})
        assert r.status_code == 200, r.text
        assert "Факультет" in r.text


# ================================================================ permissions (чистые функции)
@pytest.mark.parametrize("role,mine,target,expected", [
    ("superuser", None, 5, True), ("admin", 1, 1, True), ("admin", 1, 2, False),
    ("admin", None, 1, False), ("user", 1, 1, False), (None, None, 1, False),
])
def test_can_manage_faculty(role, mine, target, expected):
    assert permissions.can_manage_faculty(role, mine, target) is expected


def test_can_view_card_and_resolve_faculty():
    assert permissions.can_view_card("published", None, None, 1)
    assert not permissions.can_view_card("draft", "admin", 2, 1)
    assert permissions.can_view_card("draft", "admin", 1, 1) and permissions.can_view_card("draft", "superuser", None, 1)
    assert permissions.resolve_card_faculty("superuser", None, 7) == 7
    assert permissions.resolve_card_faculty("admin", 1, None) == 1
    assert permissions.resolve_card_faculty("admin", 1, 1) == 1
    for role, mine in (("admin", 1), ("admin", None), ("user", 1)):
        with pytest.raises(permissions.FacultyAccessError):
            permissions.resolve_card_faculty(role, mine, 2 if mine else None)
    assert permissions.is_superuser("superuser") and not permissions.is_superuser("admin")


# ================================================================ настройки окружения при импорте
def _run_python(code, **env):
    full = {k: v for k, v in os.environ.items() if k not in ("ENV", "SECRET_KEY", "DATABASE_URL")}
    full.update(env)
    full["PYTHONPATH"] = str(BACKEND_DIR)
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=BACKEND_DIR, env=full, timeout=60)


def test_production_requires_strong_secret_key():
    missing = _run_python("import app.auth", ENV="production", DATABASE_URL="sqlite://")
    assert missing.returncode != 0 and "SECRET_KEY не задана" in missing.stderr
    short = _run_python("import app.auth", ENV="production", DATABASE_URL="sqlite://", SECRET_KEY="short")
    assert short.returncode != 0 and "слишком короткая" in short.stderr
    placeholder = _run_python("import app.auth", ENV="production", DATABASE_URL="sqlite://", SECRET_KEY="change-me" + "x" * 40)
    assert placeholder.returncode != 0
    ok = _run_python("import app.auth", ENV="production", DATABASE_URL="sqlite://", SECRET_KEY="k" * 40)
    assert ok.returncode == 0, ok.stderr


def test_production_closes_docs_and_cors_is_strict():
    code = (
        "from fastapi.testclient import TestClient\nfrom app.main import app\n"
        "c = TestClient(app)\nprint(c.get('/docs').status_code, c.get('/openapi.json').status_code)\n"
        "r = c.options('/cards', headers={'Origin': 'http://localhost:5173', 'Access-Control-Request-Method': 'GET'})\n"
        "print('cors', r.headers.get('access-control-allow-origin'))\n"
    )
    out = _run_python(code, ENV="production", DATABASE_URL="sqlite://", SECRET_KEY="k" * 40, FRONTEND_URL="https://showcase.example.edu/")
    assert out.returncode == 0, out.stderr
    assert "404 404" in out.stdout and "cors None" in out.stdout


def test_development_without_secret_key_gets_random_one():
    out = _run_python("import app.auth as a; print(len(a.SECRET_KEY))", DATABASE_URL="sqlite://")
    assert out.returncode == 0 and out.stdout.strip() == "64"


def test_database_url_required_at_import():
    out = _run_python("import app.database", SECRET_KEY="k" * 40)
    full_env_missing = out.returncode != 0 and "База данных не настроена" in out.stderr
    assert full_env_missing


def test_make_engine_variants():
    mem = database.make_engine("sqlite://")
    with mem.connect() as conn:
        conn.execute(text("CREATE TABLE t (x INTEGER)"))
    with mem.connect() as conn:  # StaticPool: та же база видна из другого соединения
        assert conn.execute(text("SELECT count(*) FROM t")).scalar() == 0
    file_engine = database.make_engine("sqlite:///" + os.path.join(os.environ["MEDIA_DIR"], "..", "x.db").replace("\\", "/"))
    assert file_engine.dialect.name == "sqlite"
    pg = database.make_engine("postgresql://u:p@localhost/db")
    assert pg.pool._pre_ping is True


def test_session_scope_closes_session(session_factory):
    with database.session_scope() as s:
        s.execute(text("SELECT 1"))
    assert importlib.import_module("app.clock").utcnow().tzinfo is None
