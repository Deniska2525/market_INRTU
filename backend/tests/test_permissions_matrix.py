# -*- coding: utf-8 -*-
"""Матрица «роль × метод API» по таблице прав.

Роли: visitor (аноним), user, admin_a (админ факультета А), admin_b (админ чужого факультета),
admin_nofac (админ без факультета — по таблице прав работать не может ни с чем) и superuser.
Каждая пара «эндпоинт × роль» — отдельный тест на чистой базе, поэтому разрушающие запросы
(DELETE) друг другу не мешают.
"""
import pytest

from tests.conftest import PNG

ROLES = ["visitor", "user", "admin_a", "admin_b", "admin_nofac", "superuser"]


@pytest.fixture
def world(make):
    fa, fb = make.faculty("Факультет А"), make.faculty("Факультет Б")
    users = {
        "user": make.user("user"),
        "admin_a": make.user("admin", faculty=fa),
        "admin_b": make.user("admin", faculty=fb),
        "admin_nofac": make.user("admin"),
        "superuser": make.user("superuser"),
    }
    pub = make.card(fa, "Опубликованная А", status="published", tags=["ии"], author=users["admin_a"])
    draft = make.card(fa, "Черновик А", status="draft", author=users["admin_a"])
    return {
        "fa": fa, "fb": fb, "users": users, "pub": pub, "draft": draft,
        "inquiry": make.inquiry(pub),
        "media": make.media(owner=users["admin_a"]),
        "tag": make.tag("лишний"),
        "empty_faculty": make.faculty("Пустой факультет"),
        "headers": {role: make.headers(u) for role, u in users.items()},
    }


def card_body(w, **extra):
    body = {"faculty_id": w["fa"].id, "title": "Новая", "summary": "Кратко", "status": "draft"}
    body.update(extra)
    return body


# (id, метод, путь(w), kwargs(w), {роль: статус}); роли без записи берут значение "default"
def E(name, method, path, kwargs, **expect):
    return pytest.param(method, path, kwargs, expect, id=name)


PUBLIC = {r: 200 for r in ROLES}
STAFF_READ = {"visitor": 401, "user": 403, "admin_nofac": 403, "admin_a": 200, "admin_b": 200, "superuser": 200}
SUPER_ONLY = lambda ok: {"visitor": 401, "user": 403, "admin_a": 403, "admin_b": 403, "admin_nofac": 403, "superuser": ok}  # noqa: E731

CASES = [
    # --- публичное чтение
    E("GET /health", "GET", lambda w: "/health", lambda w: {}, **PUBLIC),
    E("GET /ready", "GET", lambda w: "/ready", lambda w: {}, **PUBLIC),
    E("GET /cards", "GET", lambda w: "/cards", lambda w: {}, **PUBLIC),
    E("GET /cards/{published}", "GET", lambda w: f"/cards/{w['pub'].id}", lambda w: {}, **PUBLIC),
    E("GET /cards/{draft}", "GET", lambda w: f"/cards/{w['draft'].id}", lambda w: {},
      visitor=404, user=404, admin_a=200, admin_b=404, admin_nofac=404, superuser=200),
    E("GET /faculties", "GET", lambda w: "/faculties", lambda w: {}, **PUBLIC),
    E("GET /faculties/{id}", "GET", lambda w: f"/faculties/{w['fa'].id}", lambda w: {}, **PUBLIC),
    E("GET /tags", "GET", lambda w: "/tags", lambda w: {}, **PUBLIC),
    E("POST /ai-search/", "POST", lambda w: "/ai-search/", lambda w: {"json": {"query": "ии"}}, **PUBLIC),
    E("GET /media/{id}/file", "GET", lambda w: f"/media/{w['media'].id}/file", lambda w: {}, **PUBLIC),
    E("POST /cards/{published}/inquiries", "POST", lambda w: f"/cards/{w['pub'].id}/inquiries",
      lambda w: {"json": {"name": "Иван", "email": "i@example.com", "message": "Нужна разработка"}},
      **{r: 201 for r in ROLES}),
    # --- свой профиль
    E("GET /users/me", "GET", lambda w: "/users/me", lambda w: {}, **{**PUBLIC, "visitor": 401}),
    E("PUT /users/me", "PUT", lambda w: "/users/me", lambda w: {"json": {"bio": "о себе"}}, **{**PUBLIC, "visitor": 401}),
    # --- карточки: управление
    E("GET /cards/manage", "GET", lambda w: "/cards/manage", lambda w: {}, **STAFF_READ),
    E("GET /cards/manage/stats", "GET", lambda w: "/cards/manage/stats", lambda w: {}, **STAFF_READ),
    E("POST /cards", "POST", lambda w: "/cards", lambda w: {"json": card_body(w)},
      visitor=401, user=403, admin_nofac=403, admin_a=201, admin_b=403, superuser=201),
    E("PUT /cards/{draft}", "PUT", lambda w: f"/cards/{w['draft'].id}", lambda w: {"json": card_body(w, title="Правка")},
      visitor=401, user=403, admin_nofac=403, admin_a=200, admin_b=404, superuser=200),
    E("PUT /cards/{published} чужим админом", "PUT", lambda w: f"/cards/{w['pub'].id}", lambda w: {"json": card_body(w)},
      visitor=401, user=403, admin_nofac=403, admin_a=200, admin_b=403, superuser=200),
    E("PUT /cards/{draft}/status", "PUT", lambda w: f"/cards/{w['draft'].id}/status", lambda w: {"json": {"status": "published"}},
      visitor=401, user=403, admin_nofac=403, admin_a=200, admin_b=404, superuser=200),
    E("PUT /cards/{published}/status", "PUT", lambda w: f"/cards/{w['pub'].id}/status", lambda w: {"json": {"status": "draft"}},
      visitor=401, user=403, admin_nofac=403, admin_a=200, admin_b=403, superuser=200),
    E("DELETE /cards/{draft}", "DELETE", lambda w: f"/cards/{w['draft'].id}", lambda w: {},
      visitor=401, user=403, admin_nofac=403, admin_a=200, admin_b=404, superuser=200),
    E("DELETE /cards/{published}", "DELETE", lambda w: f"/cards/{w['pub'].id}", lambda w: {},
      visitor=401, user=403, admin_nofac=403, admin_a=200, admin_b=403, superuser=200),
    # --- заявки
    E("GET /inquiries", "GET", lambda w: "/inquiries", lambda w: {}, **STAFF_READ),
    E("PUT /inquiries/{id}/status", "PUT", lambda w: f"/inquiries/{w['inquiry'].id}/status", lambda w: {"json": {"status": "done"}},
      visitor=401, user=403, admin_nofac=403, admin_a=200, admin_b=404, superuser=200),
    E("DELETE /inquiries/{id}", "DELETE", lambda w: f"/inquiries/{w['inquiry'].id}", lambda w: {},
      visitor=401, user=403, admin_nofac=403, admin_a=200, admin_b=404, superuser=200),
    # --- факультеты и теги: только суперадмин
    E("POST /faculties", "POST", lambda w: "/faculties", lambda w: {"json": {"name": "Новый факультет"}}, **SUPER_ONLY(201)),
    E("PUT /faculties/{id}", "PUT", lambda w: f"/faculties/{w['fb'].id}", lambda w: {"json": {"name": "Переименован"}}, **SUPER_ONLY(200)),
    E("DELETE /faculties/{id}", "DELETE", lambda w: f"/faculties/{w['empty_faculty'].id}", lambda w: {}, **SUPER_ONLY(200)),
    E("DELETE /tags/{id}", "DELETE", lambda w: f"/tags/{w['tag'].id}", lambda w: {}, **SUPER_ONLY(200)),
    # --- администрирование: только суперадмин
    E("GET /admin/stats", "GET", lambda w: "/admin/stats", lambda w: {}, **SUPER_ONLY(200)),
    E("GET /admin/users", "GET", lambda w: "/admin/users", lambda w: {}, **SUPER_ONLY(200)),
    E("POST /admin/users", "POST", lambda w: "/admin/users",
      lambda w: {"json": {"username": "newadmin", "email": "na@example.com", "password": "Passw0rd-new", "faculty_id": w["fa"].id}},
      **SUPER_ONLY(201)),
    E("PUT /admin/users/{id}", "PUT", lambda w: f"/admin/users/{w['users']['user'].id}", lambda w: {"json": {"full_name": "Новое имя"}}, **SUPER_ONLY(200)),
    E("DELETE /admin/users/{id}", "DELETE", lambda w: f"/admin/users/{w['users']['user'].id}", lambda w: {}, **SUPER_ONLY(200)),
    # --- медиатека
    E("GET /media", "GET", lambda w: "/media", lambda w: {}, **STAFF_READ),
    E("POST /media", "POST", lambda w: "/media?filename=a.png", lambda w: {"content": PNG},
      visitor=401, user=403, admin_nofac=403, admin_a=201, admin_b=201, superuser=201),
    E("DELETE /media/{id}", "DELETE", lambda w: f"/media/{w['media'].id}", lambda w: {},
      visitor=401, user=403, admin_nofac=403, admin_a=200, admin_b=404, superuser=200),
]


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("method,path,kwargs,expect", CASES)
def test_role_method_matrix(client, world, method, path, kwargs, expect, role):
    # Чужой ЧЕРНОВИК администратору другого факультета не показывается вовсе (404), а чужая
    # ОПУБЛИКОВАННАЯ карточка видна, но менять её нельзя (403) — различие намеренное.
    headers = world["headers"].get(role, {})
    response = client.request(method, path(world), headers=headers, **kwargs(world))
    assert response.status_code == expect[role], (method, path(world), role, response.text)


def test_matrix_covers_every_role_for_every_case():
    for case in CASES:
        assert set(case.values[3]) == set(ROLES), case.id
