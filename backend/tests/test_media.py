# -*- coding: utf-8 -*-
import os

import pytest

from app import models
from app.routers import media as media_router
from tests.conftest import GIF, JPEG, PNG, WEBP


@pytest.fixture
def staff(make):
    fa = make.faculty()
    return {"fa": fa, "admin": make.user("admin", faculty=fa), "other": make.user("admin", faculty=make.faculty()), "super": make.user("superuser")}


def upload(client, headers, data, filename="photo.png", **params):
    return client.post("/media", params={"filename": filename, **params}, headers=headers, content=data)


@pytest.mark.parametrize("data,mime,ext", [(PNG, "image/png", ".png"), (JPEG, "image/jpeg", ".jpg"), (GIF, "image/gif", ".gif"), (WEBP, "image/webp", ".webp")])
def test_upload_detects_type_by_signature(client, make, staff, data, mime, ext, tmp_path):
    r = upload(client, make.headers(staff["admin"]), data, filename="named.bin")
    assert r.status_code == 201
    out = r.json()
    assert out["mime_type"] == mime and out["kind"] == "image" and out["size"] == len(data)
    assert out["url"] == f"/media/{out['id']}/file" and out["owner_id"] == staff["admin"].id
    assert [f for f in os.listdir(tmp_path / "media") if f.endswith(ext)]


def test_upload_rejects_non_images_even_with_image_name(client, make, staff):
    r = upload(client, make.headers(staff["admin"]), b"<html><script>alert(1)</script></html>", filename="evil.png")
    assert r.status_code == 415


def test_upload_rejects_svg_and_pdf(client, make, staff):
    h = make.headers(staff["admin"])
    assert upload(client, h, b'<svg xmlns="http://www.w3.org/2000/svg"/>', filename="a.svg").status_code == 415
    assert upload(client, h, b"%PDF-1.4 ...", filename="a.pdf").status_code == 415


def test_upload_rejects_files_kind(client, make, staff):
    assert upload(client, make.headers(staff["admin"]), PNG, kind="file").status_code == 415


def test_upload_empty_body(client, make, staff, tmp_path):
    assert upload(client, make.headers(staff["admin"]), b"").status_code == 400
    assert not [f for f in os.listdir(tmp_path / "media")]  # временный файл убран


def test_upload_requires_filename(client, make, staff):
    assert client.post("/media", headers=make.headers(staff["admin"]), content=PNG).status_code == 422


def test_upload_too_large_by_content_length(client, make, staff, monkeypatch):
    monkeypatch.setenv("MAX_IMAGE_MB", "0.0001")  # ~104 байта
    r = upload(client, make.headers(staff["admin"]), PNG + b"x" * 200)
    assert r.status_code == 413 and "МБ" in r.json()["detail"]


def test_upload_too_large_while_streaming(client, make, staff, monkeypatch, tmp_path):
    """Content-Length не указан (chunked): лимит всё равно срабатывает, файл не остаётся."""
    monkeypatch.setenv("MAX_IMAGE_MB", "0.0001")

    def chunks():
        yield PNG
        yield b"x" * 200

    r = client.post("/media", params={"filename": "a.png"}, headers=make.headers(staff["admin"]), content=chunks())
    assert r.status_code == 413
    assert not os.listdir(tmp_path / "media")


def test_filename_is_sanitized_and_not_used_on_disk(client, make, staff, db, tmp_path):
    r = upload(client, make.headers(staff["admin"]), PNG, filename="../../etc/pa<ss>wd.png")
    assert r.json()["filename"] == "passwd.png"
    stored = db.query(models.MediaFile).one().stored_name
    assert "/" not in stored and ".." not in stored and (tmp_path / "media" / stored).is_file()


def test_serve_image_headers_and_body(client, make, staff):
    item = upload(client, make.headers(staff["admin"]), PNG).json()
    r = client.get(f"/media/{item['id']}/file")
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-security-policy"] == "default-src 'none'; sandbox"
    assert "immutable" in r.headers["cache-control"] and "max-age=31536000" in r.headers["cache-control"]


def test_serve_missing_record_or_file(client, make, staff, db):
    assert client.get("/media/999/file").status_code == 404
    ghost = make.media(owner=staff["admin"], data=None, stored_name="nowhere.png")  # записи есть, файла на диске нет
    assert client.get(f"/media/{ghost.id}/file").status_code == 404


def test_serve_only_images(client, make, staff):
    doc = make.media(owner=staff["admin"], kind="file", data=b"abc", mime_type="application/zip")
    assert client.get(f"/media/{doc.id}/file").status_code == 404


def test_list_scoped_by_owner_and_filters(client, make, staff):
    make.media(owner=staff["admin"])
    make.media(owner=staff["admin"])
    make.media(owner=staff["other"])
    make.media(owner=staff["admin"], kind="file", data=b"zz")
    assert len(client.get("/media", headers=make.headers(staff["admin"])).json()) == 3
    assert len(client.get("/media", headers=make.headers(staff["super"])).json()) == 4
    imgs = client.get("/media", headers=make.headers(staff["super"]), params={"kind": "image"}).json()
    assert len(imgs) == 3 and all(i["url"] for i in imgs)
    files = client.get("/media", headers=make.headers(staff["super"]), params={"kind": "file"}).json()
    assert files[0]["url"] is None
    page = client.get("/media", headers=make.headers(staff["super"]), params={"skip": 1, "limit": 2}).json()
    assert len(page) == 2 and page[0]["id"] > page[1]["id"]
    assert client.get("/media", headers=make.headers(staff["super"]), params={"kind": "video"}).status_code == 422


def test_delete_own_removes_record_and_file(client, make, staff, tmp_path):
    item = upload(client, make.headers(staff["admin"]), PNG).json()
    assert len(os.listdir(tmp_path / "media")) == 1
    assert client.delete(f"/media/{item['id']}", headers=make.headers(staff["admin"])).json() == {"message": "Media deleted"}
    assert os.listdir(tmp_path / "media") == []
    assert client.get(f"/media/{item['id']}/file").status_code == 404


def test_delete_foreign_hidden_unless_superuser(client, make, staff):
    item = make.media(owner=staff["admin"])
    assert client.delete(f"/media/{item.id}", headers=make.headers(staff["other"])).status_code == 404
    assert client.delete(f"/media/{item.id}", headers=make.headers(staff["super"])).status_code == 200
    assert client.delete("/media/999", headers=make.headers(staff["super"])).status_code == 404


def test_cannot_delete_image_used_in_card(client, make, staff):
    cover = make.media(owner=staff["admin"])
    in_gallery = make.media(owner=staff["admin"])
    make.card(staff["fa"], cover_media_id=cover.id, gallery=[in_gallery.id])
    h = make.headers(staff["admin"])
    assert client.delete(f"/media/{cover.id}", headers=h).status_code == 409
    assert client.delete(f"/media/{in_gallery.id}", headers=h).status_code == 409
    free = make.media(owner=staff["admin"])
    assert client.delete(f"/media/{free.id}", headers=h).status_code == 200


# ---------------------------------------------------------------- режим MEDIA_STORAGE=db
def test_db_mode_stores_image_in_database(client, make, staff, db, monkeypatch, tmp_path):
    monkeypatch.setenv("MEDIA_STORAGE", "db")
    r = upload(client, make.headers(staff["admin"]), JPEG, filename="a.jpg")
    assert r.status_code == 201
    row = db.query(models.MediaFile).one()
    assert bytes(row.data) == JPEG and row.sha256 and row.mime_type == "image/jpeg"
    assert not (tmp_path / "media").exists() or not os.listdir(tmp_path / "media")
    served = client.get(f"/media/{row.id}/file")
    assert served.content == JPEG and served.headers["x-content-type-options"] == "nosniff"


def test_db_mode_validation(client, make, staff, monkeypatch):
    monkeypatch.setenv("MEDIA_STORAGE", "db")
    h = make.headers(staff["admin"])
    assert upload(client, h, b"").status_code == 400
    assert upload(client, h, b"not an image at all").status_code == 415
    monkeypatch.setenv("MAX_IMAGE_MB", "0.0001")
    assert upload(client, h, PNG + b"x" * 200).status_code == 413

    def chunks():
        yield PNG
        yield b"x" * 200

    assert client.post("/media", params={"filename": "a.png"}, headers=h, content=chunks()).status_code == 413


def test_db_mode_direct_non_image_guard():
    import asyncio

    with pytest.raises(Exception) as exc:
        asyncio.run(media_router._upload_to_db(None, "a.zip", "file", 1, 10, Exception("big")))
    assert getattr(exc.value, "status_code", None) == 415


def test_settings_are_read_at_call_time(monkeypatch):
    monkeypatch.setenv("MEDIA_DIR", "/tmp/x-media")
    monkeypatch.setenv("MAX_IMAGE_MB", "2")
    monkeypatch.setenv("MAX_FILE_MB", "3")
    monkeypatch.setenv("MEDIA_STORAGE", " DB ")
    assert str(media_router.media_dir()) == "/tmp/x-media"
    assert media_router.max_image_bytes() == 2 * 1024 * 1024 and media_router.max_file_bytes() == 3 * 1024 * 1024
    assert media_router.use_db() is True
    monkeypatch.setenv("MEDIA_STORAGE", "")
    assert media_router.use_db() is False


def test_media_url_helper():
    assert media_router.media_url(5) == "/media/5/file"
    assert media_router.media_url(None) is None and media_router.media_url("5") is None
