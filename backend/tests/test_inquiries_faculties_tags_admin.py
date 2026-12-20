# -*- coding: utf-8 -*-
import pytest

from app import models


@pytest.fixture
def org(make):
    fa, fb = make.faculty("Кибернетика", "ФК"), make.faculty("Биотехнологии", "ФБТ")
    return {
        "fa": fa, "fb": fb,
        "admin": make.user("admin", faculty=fa), "admin_b": make.user("admin", faculty=fb),
        "super": make.user("superuser"), "user": make.user("user"),
    }


GOOD = {"name": " Иван ", "email": "ivan@example.com", "message": "  Нужна разработка для склада  ",
        "phone": " +7 900 ", "organization": " ООО Ромашка "}


# ================================================================ заявки
def test_inquiry_created_and_trimmed(client, make, org, db):
    card = make.card(org["fa"])
    r = client.post(f"/cards/{card.id}/inquiries", json=GOOD)
    assert r.status_code == 201
    row = db.query(models.Inquiry).one()
    assert (row.name, row.phone, row.organization, row.message) == ("Иван", "+7 900", "ООО Ромашка", "Нужна разработка для склада")
    assert row.user_id is None and row.status == "new"


def test_inquiry_remembers_logged_in_author(client, make, org, db):
    card = make.card(org["fa"])
    client.post(f"/cards/{card.id}/inquiries", json=GOOD, headers=make.headers(org["user"]))
    assert db.query(models.Inquiry).one().user_id == org["user"].id


def test_honeypot_looks_successful_but_saves_nothing(client, make, org, db):
    card = make.card(org["fa"])
    r = client.post(f"/cards/{card.id}/inquiries", json={**GOOD, "website": "http://spam.example"})
    assert r.status_code == 201 and r.json() == {"message": "Заявка отправлена"}
    assert db.query(models.Inquiry).count() == 0


def test_inquiry_only_for_published_existing_card(client, make, org):
    draft = make.card(org["fa"], status="draft")
    assert client.post(f"/cards/{draft.id}/inquiries", json=GOOD).status_code == 404
    assert client.post("/cards/999/inquiries", json=GOOD).status_code == 404


@pytest.mark.parametrize("patch", [{"email": "bad"}, {"message": "кр"}, {"name": ""}, {"message": "x" * 2001}])
def test_inquiry_validation(client, make, org, patch):
    card = make.card(org["fa"])
    assert client.post(f"/cards/{card.id}/inquiries", json={**GOOD, **patch}).status_code == 422


def test_inquiry_listing_scoped_and_filtered(client, make, org):
    ca, cb = make.card(org["fa"]), make.card(org["fb"])
    make.inquiry(ca, status="new")
    make.inquiry(ca, status="done")
    make.inquiry(cb, status="new")
    mine = client.get("/inquiries", headers=make.headers(org["admin"])).json()
    assert len(mine) == 2 and {i["faculty_id"] for i in mine} == {org["fa"].id}
    assert [i["status"] for i in client.get("/inquiries", headers=make.headers(org["admin"]), params={"status": "done"}).json()] == ["done"]
    assert len(client.get("/inquiries", headers=make.headers(org["admin"]), params={"faculty_id": org["fb"].id}).json()) == 2
    sup = make.headers(org["super"])
    assert len(client.get("/inquiries", headers=sup).json()) == 3
    assert len(client.get("/inquiries", headers=sup, params={"faculty_id": org["fb"].id}).json()) == 1
    assert client.get("/inquiries", headers=sup, params={"status": "bogus"}).status_code == 422
    assert client.get("/inquiries", headers=sup, params={"skip": 2, "limit": 5}).json().__len__() == 1


def test_inquiry_status_and_delete(client, make, org, db):
    inq = make.inquiry(make.card(org["fa"]))
    h = make.headers(org["admin"])
    out = client.put(f"/inquiries/{inq.id}/status", headers=h, json={"status": "in_progress"}).json()
    assert out["status"] == "in_progress" and out["card_title"]
    assert client.put(f"/inquiries/{inq.id}/status", headers=h, json={"status": "bogus"}).status_code == 422
    assert client.put("/inquiries/999/status", headers=h, json={"status": "done"}).status_code == 404
    assert client.delete(f"/inquiries/{inq.id}", headers=h).json() == {"message": "Inquiry deleted"}
    assert db.query(models.Inquiry).count() == 0


# ================================================================ факультеты
def test_faculty_list_with_published_counts(client, make, org):
    make.card(org["fa"], status="published")
    make.card(org["fa"], status="draft")
    data = {f["name"]: f["cards_count"] for f in client.get("/faculties").json()}
    assert data == {"Биотехнологии": 0, "Кибернетика": 1}
    assert [f["name"] for f in client.get("/faculties").json()] == ["Биотехнологии", "Кибернетика"]  # по алфавиту
    assert client.get(f"/faculties/{org['fa'].id}").json()["cards_count"] == 1
    assert client.get("/faculties/999").status_code == 404


def test_faculty_create_update_delete(client, make, org):
    h = make.headers(org["super"])
    created = client.post("/faculties", headers=h, json={"name": "  Энергетика ", "short_name": " ФЭ ", "description": "  "})
    assert created.status_code == 201
    out = created.json()
    assert (out["name"], out["short_name"], out["description"], out["cards_count"]) == ("Энергетика", "ФЭ", None, 0)
    upd = client.put(f"/faculties/{out['id']}", headers=h, json={"name": "Энергетика и сети", "description": "Описание"})
    assert upd.json()["name"] == "Энергетика и сети" and upd.json()["short_name"] is None
    assert client.put("/faculties/999", headers=h, json={"name": "Нет такого"}).status_code == 404
    assert client.delete(f"/faculties/{out['id']}", headers=h).status_code == 200
    assert client.delete(f"/faculties/{out['id']}", headers=h).status_code == 404


def test_faculty_name_unique_case_insensitive(client, make, org):
    # Латиница: lower() в SQLite не понимает кириллицу (в PostgreSQL проверка работает и для неё)
    h = make.headers(org["super"])
    latin = make.faculty("Cyber Faculty")
    assert client.post("/faculties", headers=h, json={"name": "cyber faculty"}).status_code == 409
    assert client.put(f"/faculties/{org['fb'].id}", headers=h, json={"name": "CYBER FACULTY"}).status_code == 409
    assert client.put(f"/faculties/{latin.id}", headers=h, json={"name": "CYBER FACULTY"}).status_code == 200  # себя можно


def test_faculty_validation(client, make, org):
    assert client.post("/faculties", headers=make.headers(org["super"]), json={"name": "x"}).status_code == 422


def test_faculty_with_cards_or_admins_cannot_be_deleted(client, make, org):
    h = make.headers(org["super"])
    assert client.delete(f"/faculties/{org['fa'].id}", headers=h).status_code == 409  # админ
    empty = make.faculty()
    make.card(empty)
    r = client.delete(f"/faculties/{empty.id}", headers=h)
    assert r.status_code == 409 and "карточки" in r.json()["detail"]


# ================================================================ теги
def test_public_tags_only_from_published_cards_sorted_by_count(client, make, org):
    make.card(org["fa"], tags=["ии", "робот"])
    make.card(org["fa"], tags=["ии"])
    make.card(org["fb"], tags=["белок"])
    make.card(org["fa"], status="draft", tags=["секрет"])
    tags = client.get("/tags").json()
    assert [(t["name"], t["count"]) for t in tags] == [("ии", 2), ("белок", 1), ("робот", 1)]
    assert [t["name"] for t in client.get("/tags", params={"faculty_id": org["fb"].id}).json()] == ["белок"]
    assert len(client.get("/tags", params={"limit": 1}).json()) == 1


def test_delete_tag_detaches_from_cards(client, make, org):
    card = make.card(org["fa"], tags=["ии", "робот"])
    tag = make.tag("ии")
    h = make.headers(org["super"])
    assert client.delete(f"/tags/{tag.id}", headers=h).status_code == 200
    assert client.get(f"/cards/{card.id}").json()["tags"] == ["робот"]
    assert client.delete(f"/tags/{tag.id}", headers=h).status_code == 404


# ================================================================ admin
def test_admin_stats(client, make, org):
    c = make.card(org["fa"])
    make.card(org["fa"], status="draft")
    make.inquiry(c)
    assert client.get("/admin/stats", headers=make.headers(org["super"])).json() == {
        "faculties": 2, "cards_total": 2, "cards_published": 1, "inquiries_new": 1, "users_total": 4, "admins_total": 2}


def test_admin_user_listing_filters(client, make, org):
    h = make.headers(org["super"])
    make.user(username="anna_smirnova", email="anna@example.com", full_name="Анна Смирнова")
    make.user(username="percent", full_name="100% готов")
    assert len(client.get("/admin/users", headers=h).json()) == 6
    assert {u["role"] for u in client.get("/admin/users", headers=h, params={"role": "admin"}).json()} == {"admin"}
    assert len(client.get("/admin/users", headers=h, params={"faculty_id": org["fa"].id}).json()) == 1
    assert [u["username"] for u in client.get("/admin/users", headers=h, params={"search": "Смирн"}).json()] == ["anna_smirnova"]
    assert [u["username"] for u in client.get("/admin/users", headers=h, params={"search": "ANNA@"}).json()] == ["anna_smirnova"]
    assert [u["username"] for u in client.get("/admin/users", headers=h, params={"search": "100%"}).json()] == ["percent"]
    assert client.get("/admin/users", headers=h, params={"role": "boss"}).status_code == 422
    assert len(client.get("/admin/users", headers=h, params={"skip": 5, "limit": 10}).json()) == 1


def test_create_faculty_admin(client, make, org, db):
    h = make.headers(org["super"])
    payload = {"username": "newadm", "email": "newadm@example.com", "password": "Passw0rd-x", "faculty_id": org["fb"].id, "full_name": "  Админ  "}
    r = client.post("/admin/users", headers=h, json=payload)
    assert r.status_code == 201
    assert (r.json()["role"], r.json()["faculty_id"], r.json()["faculty_name"], r.json()["full_name"]) == ("admin", org["fb"].id, "Биотехнологии", "Админ")
    assert client.post("/admin/users", headers=h, json=payload).status_code == 400
    assert client.post("/admin/users", headers=h, json={**payload, "username": "z1", "email": "z@example.com", "faculty_id": 999}).status_code == 422
    assert client.post("/admin/users", headers=h, json={**payload, "username": "z2", "email": "z2@example.com", "password": "nodigitshere"}).status_code == 422
    assert client.post("/admin/users", headers=h, json={**payload, "username": "z3", "email": "z3@example.com", "faculty_id": None}).status_code == 422


def test_new_admin_can_log_in_and_work(client, make, org):
    h = make.headers(org["super"])
    client.post("/admin/users", headers=h, json={"username": "newadm", "email": "n@example.com", "password": "Passw0rd-x", "faculty_id": org["fa"].id})
    token = client.post("/users/login", json={"username": "newadm", "password": "Passw0rd-x"}).json()["access_token"]
    assert client.get("/cards/manage", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_update_user_role_and_faculty_rules(client, make, org):
    h = make.headers(org["super"])
    plain = make.user("user", username="plain")
    uid = plain.id
    assert client.put(f"/admin/users/{uid}", headers=h, json={"role": "admin"}).status_code == 422   # без факультета
    assert client.put(f"/admin/users/{uid}", headers=h, json={"role": "admin", "faculty_id": 999}).status_code == 422
    promoted = client.put(f"/admin/users/{uid}", headers=h, json={"role": "admin", "faculty_id": org["fa"].id}).json()
    assert promoted["role"] == "admin" and promoted["faculty_id"] == org["fa"].id
    # смена факультета админа
    assert client.put(f"/admin/users/{uid}", headers=h, json={"faculty_id": org["fb"].id}).json()["faculty_id"] == org["fb"].id
    # разжалование снимает факультет
    demoted = client.put(f"/admin/users/{uid}", headers=h, json={"role": "user"}).json()
    assert demoted["role"] == "user" and demoted["faculty_id"] is None
    # суперадмином сделать нельзя
    assert client.put(f"/admin/users/{uid}", headers=h, json={"role": "superuser"}).status_code == 422


def test_update_user_explicit_null_role_keeps_role(client, make, org):
    """Регресс: {"role": null} раньше записывал NULL в роль и «ломал» аккаунт."""
    h = make.headers(org["super"])
    r = client.put(f"/admin/users/{org['admin'].id}", headers=h, json={"role": None, "full_name": "Имя"})
    assert r.status_code == 200 and r.json()["role"] == "admin" and r.json()["faculty_id"] == org["fa"].id


def test_update_user_email_name_and_activity(client, make, org):
    h = make.headers(org["super"])
    u = make.user(username="plain", email="plain@example.com")
    assert client.put(f"/admin/users/{u.id}", headers=h, json={"email": org["user"].email}).status_code == 400
    out = client.put(f"/admin/users/{u.id}", headers=h, json={"email": "fresh@example.com", "full_name": "   ", "is_active": False}).json()
    assert out["email"] == "fresh@example.com" and out["full_name"] is None and out["is_active"] is False
    assert client.put(f"/admin/users/{u.id}", headers=h, json={"is_active": None}).json()["is_active"] is False
    assert client.put(f"/admin/users/{u.id}", headers=h, json={"email": "fresh@example.com"}).status_code == 200


def test_password_change_and_deactivation_end_sessions(client, make, org, db):
    h = make.headers(org["super"])
    u = make.user(username="victim")
    client.post("/users/login", json={"username": "victim", "password": "Passw0rd-test"})
    assert db.query(models.RefreshToken).filter_by(revoked=False).count() == 1
    client.put(f"/admin/users/{u.id}", headers=h, json={"new_password": "NewPassw0rd"})
    assert db.query(models.RefreshToken).filter_by(revoked=False).count() == 0
    assert client.post("/users/login", json={"username": "victim", "password": "NewPassw0rd"}).status_code == 200
    client.put(f"/admin/users/{u.id}", headers=h, json={"is_active": False})
    assert db.query(models.RefreshToken).filter_by(revoked=False).count() == 0
    assert client.put(f"/admin/users/{u.id}", headers=h, json={"new_password": "short"}).status_code == 422
    assert client.put(f"/admin/users/{u.id}", headers=h, json={"new_password": "lettersonly"}).status_code == 422


def test_superuser_account_is_untouchable(client, make, org):
    h = make.headers(org["super"])
    other_super = make.user("superuser")
    assert client.put(f"/admin/users/{other_super.id}", headers=h, json={"full_name": "x"}).status_code == 403
    assert client.delete(f"/admin/users/{other_super.id}", headers=h).status_code == 403
    assert client.put("/admin/users/999", headers=h, json={"full_name": "x"}).status_code == 404
    assert client.delete("/admin/users/999", headers=h).status_code == 404


def test_delete_user_keeps_content(client, make, org, db):
    h = make.headers(org["super"])
    card = make.card(org["fa"], author=org["admin"])
    inq = make.inquiry(card, user_id=org["admin"].id)
    media = make.media(owner=org["admin"])
    auth_token = client.post("/users/login", json={"username": org["admin"].username, "password": "Passw0rd-test"})
    assert auth_token.status_code == 200
    assert client.delete(f"/admin/users/{org['admin'].id}", headers=h).json() == {"message": "User deleted successfully"}
    db.expire_all()
    assert db.get(models.Card, card.id).author_id is None
    assert db.get(models.Inquiry, inq.id).user_id is None
    assert db.get(models.MediaFile, media.id).owner_id is None
    assert db.query(models.RefreshToken).count() == 0
