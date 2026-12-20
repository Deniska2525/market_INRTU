# -*- coding: utf-8 -*-
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app import models
from app.routers import cards as cards_router


@pytest.fixture
def staff(make):
    fa, fb = make.faculty("Кибернетика"), make.faculty("Биотехнологии")
    return {
        "fa": fa, "fb": fb,
        "admin": make.user("admin", faculty=fa), "admin_b": make.user("admin", faculty=fb),
        "super": make.user("superuser"),
    }


def body(**extra):
    data = {"title": "Робот", "summary": "Краткое описание", "status": "draft"}
    data.update(extra)
    return data


# ---------------------------------------------------------------- создание и публикация
def test_admin_creates_draft_in_own_faculty(client, make, staff):
    r = client.post("/cards", headers=make.headers(staff["admin"]), json=body())
    assert r.status_code == 201
    out = r.json()
    assert out["faculty_id"] == staff["fa"].id and out["status"] == "draft"
    assert out["published_at"] is None and out["can_manage"] is True


def test_published_card_gets_published_at(client, make, staff, frozen_clock):
    r = client.post("/cards", headers=make.headers(staff["admin"]), json=body(status="published"))
    assert r.json()["published_at"] == frozen_clock.now.isoformat()


def test_publish_and_unpublish_via_status_endpoint(client, make, staff, frozen_clock):
    h = make.headers(staff["admin"])
    card_id = client.post("/cards", headers=h, json=body()).json()["id"]
    frozen_clock.advance(minutes=1)
    published = client.put(f"/cards/{card_id}/status", headers=h, json={"status": "published"}).json()
    assert published["published_at"] == frozen_clock.now.isoformat()
    frozen_clock.advance(minutes=1)
    again = client.put(f"/cards/{card_id}/status", headers=h, json={"status": "published"}).json()
    assert again["published_at"] == published["published_at"]  # повторная публикация дату не сдвигает
    back = client.put(f"/cards/{card_id}/status", headers=h, json={"status": "draft"}).json()
    assert back["status"] == "draft" and back["published_at"] is None


def test_status_rejects_unknown_value(client, make, staff):
    card = make.card(staff["fa"])
    assert client.put(f"/cards/{card.id}/status", headers=make.headers(staff["admin"]), json={"status": "archived"}).status_code == 422


def test_update_keeps_published_at_while_published(client, make, staff, frozen_clock):
    h = make.headers(staff["admin"])
    card = make.card(staff["fa"], status="draft")
    first = client.put(f"/cards/{card.id}", headers=h, json=body(status="published")).json()
    frozen_clock.advance(minutes=5)
    second = client.put(f"/cards/{card.id}", headers=h, json=body(status="published", title="Новое")).json()
    assert second["published_at"] == first["published_at"] and second["title"] == "Новое"
    third = client.put(f"/cards/{card.id}", headers=h, json=body(status="draft")).json()
    assert third["published_at"] is None


def test_superuser_must_choose_faculty_on_create_but_not_on_update(client, make, staff):
    h = make.headers(staff["super"])
    assert client.post("/cards", headers=h, json=body()).status_code == 422
    created = client.post("/cards", headers=h, json=body(faculty_id=staff["fb"].id)).json()
    kept = client.put(f"/cards/{created['id']}", headers=h, json=body(title="Правка")).json()
    assert kept["faculty_id"] == staff["fb"].id
    moved = client.put(f"/cards/{created['id']}", headers=h, json=body(faculty_id=staff["fa"].id)).json()
    assert moved["faculty_id"] == staff["fa"].id


def test_unknown_faculty_rejected(client, make, staff):
    r = client.post("/cards", headers=make.headers(staff["super"]), json=body(faculty_id=9999))
    assert r.status_code == 422 and "Факультет не найден" in r.json()["detail"]


def test_admin_cannot_put_card_into_other_faculty(client, make, staff):
    r = client.post("/cards", headers=make.headers(staff["admin"]), json=body(faculty_id=staff["fb"].id))
    assert r.status_code == 403


def test_blank_title_or_summary_rejected(client, make, staff):
    h = make.headers(staff["admin"])
    assert client.post("/cards", headers=h, json=body(title="   ")).status_code == 422
    assert client.post("/cards", headers=h, json=body(summary="   ")).status_code == 422


def test_fields_are_trimmed_and_blank_optional_become_null(client, make, staff):
    r = client.post("/cards", headers=make.headers(staff["admin"]), json=body(
        title="  Робот  ", contact_name="  ", contact_phone=" +7 999 ", website="  ", description="   ")).json()
    assert r["title"] == "Робот" and r["contact_name"] is None and r["contact_phone"] == "+7 999"
    assert r["website"] is None and r["description"] is None


# ---------------------------------------------------------------- очистка HTML и ссылки
def test_description_is_sanitized(client, make, staff):
    dirty = '<p onclick="x()">Текст</p><script>alert(1)</script><a href="javascript:alert(1)">ссылка</a><b>жирный</b>'
    out = client.post("/cards", headers=make.headers(staff["admin"]), json=body(description=dirty)).json()["description"]
    assert "<script" not in out and "onclick" not in out and "javascript:" not in out
    assert "Текст" in out and "<b>жирный</b>" in out


@pytest.mark.parametrize("site", ["javascript:alert(1)", "ftp://example.com", "data:text/html,x", "mailto:a@b.c"])
def test_website_only_http_https(client, make, staff, site):
    assert client.post("/cards", headers=make.headers(staff["admin"]), json=body(website=site)).status_code == 422


def test_website_http_accepted(client, make, staff):
    r = client.post("/cards", headers=make.headers(staff["admin"]), json=body(website="https://example.edu/x"))
    assert r.status_code == 201 and r.json()["website"] == "https://example.edu/x"


# ---------------------------------------------------------------- теги
def test_tags_normalized_deduplicated_and_reused(client, make, staff, db):
    h = make.headers(staff["admin"])
    first = client.post("/cards", headers=h, json=body(tags=["  Компьютерное   Зрение ", "ИИ", "ии", ""])).json()
    assert first["tags"] == ["ии", "компьютерное зрение"]
    client.post("/cards", headers=h, json=body(tags=["ИИ", "новый"]))
    assert db.query(models.Tag).filter_by(name="ии").count() == 1
    assert db.query(models.Tag).count() == 3


def test_update_replaces_tags(client, make, staff):
    h = make.headers(staff["admin"])
    card = client.post("/cards", headers=h, json=body(tags=["a", "b"])).json()
    out = client.put(f"/cards/{card['id']}", headers=h, json=body(tags=["b", "c"])).json()
    assert out["tags"] == ["b", "c"]


@pytest.mark.parametrize("tags", [["x" * 41], ["bad<tag>"], [f"t{i}" for i in range(11)]])
def test_invalid_tags_rejected(client, make, staff, tags):
    r = client.post("/cards", headers=make.headers(staff["admin"]), json=body(tags=tags))
    assert r.status_code == 422 and r.json()["detail"].startswith("Теги")


# ---------------------------------------------------------------- изображения
def test_cover_and_gallery_must_exist_and_be_images(client, make, staff):
    h = make.headers(staff["admin"])
    assert client.post("/cards", headers=h, json=body(cover_media_id=999)).status_code == 422
    doc = make.media(owner=staff["admin"], kind="file", data=None)
    assert client.post("/cards", headers=h, json=body(gallery_media_ids=[doc.id])).status_code == 422


def test_media_of_another_user_rejected_for_admin_but_not_superuser(client, make, staff):
    foreign = make.media(owner=staff["admin_b"])
    assert client.post("/cards", headers=make.headers(staff["admin"]), json=body(cover_media_id=foreign.id)).status_code == 422
    ok = client.post("/cards", headers=make.headers(staff["super"]), json=body(faculty_id=staff["fa"].id, cover_media_id=foreign.id))
    assert ok.status_code == 201


def test_existing_media_stays_usable_on_update_after_owner_change(client, make, staff):
    shared = make.media(owner=staff["admin_b"])
    card = make.card(staff["fa"], cover_media_id=shared.id)
    r = client.put(f"/cards/{card.id}", headers=make.headers(staff["admin"]), json=body(cover_media_id=shared.id))
    assert r.status_code == 200 and r.json()["cover_url"] == f"/media/{shared.id}/file"


def test_gallery_deduplicated_limited_and_urls_built(client, make, staff):
    h = make.headers(staff["admin"])
    ids = [make.media(owner=staff["admin"]).id for _ in range(2)]
    out = client.post("/cards", headers=h, json=body(gallery_media_ids=[ids[0], ids[1], ids[0]])).json()
    assert out["gallery_media_ids"] == ids and out["gallery_urls"] == [f"/media/{i}/file" for i in ids]
    assert client.post("/cards", headers=h, json=body(gallery_media_ids=list(range(1, 8)))).status_code == 422


# ---------------------------------------------------------------- видимость и списки
def test_public_list_hides_drafts_and_sorts_newest_first(client, make, staff):
    old = make.card(staff["fa"], "Старая", published_at=datetime(2025, 1, 1))
    new = make.card(staff["fa"], "Новая", published_at=datetime(2026, 1, 1))
    make.card(staff["fa"], "Черновик", status="draft")
    titles = [c["title"] for c in client.get("/cards").json()]
    assert titles == ["Новая", "Старая"] and old.id != new.id


def test_public_list_filters(client, make, staff):
    make.card(staff["fa"], "Распознавание лиц", tags=["компьютерное зрение"], readiness="pilot", summary="Нейросеть")
    make.card(staff["fb"], "Белок из дрожжей", tags=["биотехнологии"], readiness="ready")
    assert [c["title"] for c in client.get("/cards", params={"faculty_id": staff["fb"].id}).json()] == ["Белок из дрожжей"]
    assert [c["title"] for c in client.get("/cards", params={"readiness": "pilot"}).json()] == ["Распознавание лиц"]
    assert [c["title"] for c in client.get("/cards", params={"tag": "  Компьютерное Зрение "}).json()] == ["Распознавание лиц"]
    assert client.get("/cards", params={"tag": "bad<tag>"}).json() == []
    assert [c["title"] for c in client.get("/cards", params={"q": "дрожжи"}).json()] == ["Белок из дрожжей"]
    assert client.get("/cards", params={"q": "   "}).status_code == 200
    assert client.get("/cards", params={"readiness": "nonsense"}).status_code == 422


def test_public_list_pagination(client, make, staff):
    for i in range(5):
        make.card(staff["fa"], f"К{i}", published_at=datetime(2026, 1, 1) + timedelta(days=i))
    page = client.get("/cards", params={"skip": 1, "limit": 2}).json()
    assert [c["title"] for c in page] == ["К3", "К2"]
    assert client.get("/cards", params={"limit": 0}).status_code == 422


def test_get_card_not_found_and_can_manage_flag(client, make, staff):
    card = make.card(staff["fa"])
    assert client.get("/cards/9999").status_code == 404
    assert client.get(f"/cards/{card.id}").json()["can_manage"] is False
    assert client.get(f"/cards/{card.id}", headers=make.headers(staff["admin"])).json()["can_manage"] is True
    assert client.get(f"/cards/{card.id}", headers=make.headers(staff["admin_b"])).json()["can_manage"] is False


def test_manage_list_scoped_by_faculty_and_filters(client, make, staff):
    make.card(staff["fa"], "Мой черновик", status="draft")
    make.card(staff["fa"], "Моя 100%", status="published")
    make.card(staff["fb"], "Чужая", status="published")
    mine = client.get("/cards/manage", headers=make.headers(staff["admin"])).json()
    assert {c["title"] for c in mine} == {"Мой черновик", "Моя 100%"}
    assert [c["title"] for c in client.get("/cards/manage", headers=make.headers(staff["admin"]), params={"status": "draft"}).json()] == ["Мой черновик"]
    # спецсимвол LIKE экранируется: «100%» ищется буквально
    assert [c["title"] for c in client.get("/cards/manage", headers=make.headers(staff["admin"]), params={"q": "100%"}).json()] == ["Моя 100%"]
    assert client.get("/cards/manage", headers=make.headers(staff["admin"]), params={"q": "%"}).json()[0]["title"] == "Моя 100%"
    # админ не может расширить выборку параметром faculty_id
    assert {c["title"] for c in client.get("/cards/manage", headers=make.headers(staff["admin"]), params={"faculty_id": staff["fb"].id}).json()} == {"Мой черновик", "Моя 100%"}
    sup = make.headers(staff["super"])
    assert len(client.get("/cards/manage", headers=sup).json()) == 3
    assert [c["title"] for c in client.get("/cards/manage", headers=sup, params={"faculty_id": staff["fb"].id}).json()] == ["Чужая"]


def test_manage_stats_scoped(client, make, staff):
    c1 = make.card(staff["fa"], status="published")
    make.card(staff["fa"], status="draft")
    other = make.card(staff["fb"], status="published")
    make.inquiry(c1)
    make.inquiry(c1, status="done")
    make.inquiry(other)
    assert client.get("/cards/manage/stats", headers=make.headers(staff["admin"])).json() == {
        "cards_total": 2, "cards_published": 1, "cards_draft": 1, "inquiries_new": 1}
    assert client.get("/cards/manage/stats", headers=make.headers(staff["super"])).json() == {
        "cards_total": 3, "cards_published": 2, "cards_draft": 1, "inquiries_new": 2}


def test_delete_card_removes_its_inquiries(client, make, staff, db):
    card = make.card(staff["fa"])
    make.inquiry(card)
    assert client.delete(f"/cards/{card.id}", headers=make.headers(staff["admin"])).status_code == 200
    assert db.query(models.Card).count() == 0 and db.query(models.Inquiry).count() == 0
    assert client.delete(f"/cards/{card.id}", headers=make.headers(staff["admin"])).status_code == 404


def test_commit_conflict_becomes_409():
    class FakeDb:
        rolled_back = False

        def commit(self):
            raise IntegrityError("x", {}, Exception("dup"))

        def rollback(self):
            self.rolled_back = True

    fake = FakeDb()
    with pytest.raises(HTTPException) as exc:
        cards_router._commit(fake)
    assert exc.value.status_code == 409 and fake.rolled_back
