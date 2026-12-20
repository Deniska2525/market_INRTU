# -*- coding: utf-8 -*-
from datetime import timedelta

import pytest
from jose import jwt

from app import auth, models
from app.rate_limit import limiter
from app.routers import users as users_router
from tests.conftest import DEFAULT_PASSWORD


def login(client, username, password=DEFAULT_PASSWORD):
    return client.post("/users/login", json={"username": username, "password": password})


# ---------------------------------------------------------------- регистрация
def test_register_creates_plain_user_and_ignores_role(client, db):
    r = client.post("/users/register", json={
        "username": "newbie", "email": "n@example.com", "password": "Passw0rd1",
        "full_name": "Новичок", "role": "superuser", "faculty_id": 1,
    })
    assert r.status_code == 200
    body = r.json()
    assert body["role"] == "user" and body["faculty_id"] is None
    assert "password" not in body and "hashed_password" not in body
    assert db.query(models.User).filter_by(username="newbie").one().hashed_password != "Passw0rd1"


@pytest.mark.parametrize("field,value", [("username", "dup"), ("email", "dup@example.com")])
def test_register_rejects_duplicates(client, make, field, value):
    make.user(username="dup", email="dup@example.com")
    payload = {"username": "other", "email": "other@example.com", "password": "Passw0rd1"}
    payload[field] = value
    assert client.post("/users/register", json=payload).status_code == 400


@pytest.mark.parametrize("password", ["short1", "onlyletters", "12345678", "x" * 73 + "1"])
def test_register_rejects_weak_password(client, password):
    r = client.post("/users/register", json={"username": "abc", "email": "a@example.com", "password": password})
    assert r.status_code == 422


# ---------------------------------------------------------------- вход
def test_login_success_sets_httponly_cookie_and_valid_token(client, make):
    user = make.user(username="ivan")
    r = login(client, "ivan")
    assert r.status_code == 200
    token = r.json()["access_token"]
    payload = jwt.decode(token, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
    assert payload["sub"] == "ivan" and payload["role"] == "user"
    cookie = r.headers["set-cookie"].lower()
    assert "refresh_token=" in cookie and "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).json()["id"] == user.id


def test_login_updates_last_login_and_resets_counter(client, make, db, frozen_clock):
    user = make.user(username="ivan", failed_login_attempts=3)
    assert login(client, "ivan").status_code == 200
    db.refresh(user)
    assert user.failed_login_attempts == 0 and user.last_login == frozen_clock.now


@pytest.mark.parametrize("username,password", [("ivan", "wrong-pass1"), ("ghost", DEFAULT_PASSWORD)])
def test_login_wrong_credentials_same_answer(client, make, username, password):
    make.user(username="ivan")
    r = login(client, username, password)
    assert r.status_code == 401 and r.json()["detail"] == "Incorrect username or password"
    assert r.headers["www-authenticate"] == "Bearer"


def test_lockout_after_five_failures_then_expires(client, make, db, frozen_clock):
    user = make.user(username="ivan")
    for _ in range(auth.MAX_FAILED_LOGINS):
        assert login(client, "ivan", "bad-pass1").status_code == 401
    db.refresh(user)
    assert user.locked_until == frozen_clock.now + timedelta(minutes=auth.LOCKOUT_MINUTES)
    # даже правильный пароль во время блокировки не пускает
    locked = login(client, "ivan")
    assert locked.status_code == 423 and "заблокирован" in locked.json()["detail"]
    frozen_clock.advance(minutes=auth.LOCKOUT_MINUTES + 1)
    assert login(client, "ivan").status_code == 200
    db.refresh(user)
    assert user.locked_until is None and user.failed_login_attempts == 0


def test_four_failures_do_not_lock(client, make):
    make.user(username="ivan")
    for _ in range(auth.MAX_FAILED_LOGINS - 1):
        login(client, "ivan", "bad-pass1")
    assert login(client, "ivan").status_code == 200


def test_inactive_user_cannot_log_in(client, make):
    make.user(username="off", is_active=False)
    assert login(client, "off").status_code == 401


def test_legacy_sha256_hash_is_upgraded_to_bcrypt(client, make, db):
    user = make.user(username="old")
    user.hashed_password = auth.pwd_context.hash(DEFAULT_PASSWORD, scheme="sha256_crypt")
    db.commit()
    assert login(client, "old").status_code == 200
    db.refresh(user)
    assert user.hashed_password.startswith("$2")


def test_login_rate_limit_returns_429(client, make):
    make.user(username="ivan")
    limiter.enabled = True
    limiter.reset()
    codes = [login(client, "ivan", "bad-pass1").status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429


# ---------------------------------------------------------------- refresh / logout
def test_refresh_rotates_token_and_old_one_stops_working(client, make, db):
    make.user(username="ivan")
    login(client, "ivan")
    old = client.cookies.get("refresh_token")
    r = client.post("/users/refresh")
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"
    new = client.cookies.get("refresh_token")
    assert new and new != old
    assert db.query(models.RefreshToken).filter_by(revoked=True).count() == 1
    # повторное использование старого токена (кража) не работает
    client.cookies.clear()
    client.cookies.set("refresh_token", old, path="/")
    assert client.post("/users/refresh").status_code == 401


def test_refresh_without_cookie(client):
    r = client.post("/users/refresh")
    assert r.status_code == 401 and r.json()["detail"] == "No refresh token"


def test_refresh_with_unknown_token(client):
    client.cookies.set("refresh_token", "garbage", path="/")
    assert client.post("/users/refresh").status_code == 401


def test_refresh_expired_token(client, make, frozen_clock):
    make.user(username="ivan")
    login(client, "ivan")
    frozen_clock.advance(days=auth.REFRESH_TOKEN_EXPIRE_DAYS, minutes=1)
    assert client.post("/users/refresh").status_code == 401


def test_refresh_for_deactivated_user(client, make, db):
    user = make.user(username="ivan")
    login(client, "ivan")
    user.is_active = False
    db.commit()
    assert client.post("/users/refresh").status_code == 401


def test_logout_revokes_token_and_clears_cookie(client, make):
    make.user(username="ivan")
    login(client, "ivan")
    r = client.post("/users/logout")
    assert r.status_code == 200 and r.json() == {"message": "Logged out"}
    assert 'refresh_token=""' in r.headers["set-cookie"] or "max-age=0" in r.headers["set-cookie"].lower()
    client.cookies.set("refresh_token", "x", path="/")  # старое значение уже недействительно
    assert client.post("/users/refresh").status_code == 401


def test_logout_revokes_in_database(client, make, db):
    make.user(username="ivan")
    login(client, "ivan")
    client.post("/users/logout")
    assert db.query(models.RefreshToken).one().revoked is True


def test_logout_without_cookie_is_ok(client):
    assert client.post("/users/logout").status_code == 200


def test_revoke_all_user_tokens(db, make):
    user = make.user()
    other = make.user()
    for u in (user, user, other):
        auth.create_refresh_token(db, u)
    auth.revoke_all_user_tokens(db, user.id)
    assert db.query(models.RefreshToken).filter_by(user_id=user.id, revoked=False).count() == 0
    assert db.query(models.RefreshToken).filter_by(user_id=other.id, revoked=False).count() == 1


def test_cookie_path_and_secure_flags(client, make, monkeypatch):
    make.user(username="ivan")
    monkeypatch.setattr(users_router, "REFRESH_COOKIE_PATH", "/api/users")
    monkeypatch.setattr(users_router, "_COOKIE_SECURE", True)
    cookie = login(client, "ivan").headers["set-cookie"].lower()
    assert "path=/api/users" in cookie and "secure" in cookie


# ---------------------------------------------------------------- токен доступа
def test_me_requires_valid_token(client, make):
    assert client.get("/users/me").status_code == 401
    assert client.get("/users/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_token_without_subject_or_unknown_user_rejected(client):
    no_sub = jwt.encode({"role": "user"}, auth.SECRET_KEY, algorithm=auth.ALGORITHM)
    ghost = auth.create_access_token({"sub": "ghost"})
    for token in (no_sub, ghost):
        assert client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_signed_with_other_key_rejected(client, make):
    make.user(username="ivan")
    forged = jwt.encode({"sub": "ivan"}, "another-secret", algorithm=auth.ALGORITHM)
    assert client.get("/users/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_expired_access_token_rejected(client, make):
    make.user(username="ivan")
    token = auth.create_access_token({"sub": "ivan"}, expires_delta=timedelta(seconds=-5))
    assert client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_default_expiry_is_fifteen_minutes(frozen_clock):
    token = auth.create_access_token({"sub": "x"})
    exp = jwt.decode(token, auth.SECRET_KEY, algorithms=[auth.ALGORITHM], options={"verify_exp": False})["exp"]
    assert exp - int(frozen_clock.now.replace(tzinfo=__import__("datetime").timezone.utc).timestamp()) == 15 * 60


def test_inactive_user_gets_400_on_me(client, make):
    user = make.user(is_active=False)
    assert client.get("/users/me", headers=make.headers(user)).status_code == 400


def test_optional_auth_on_public_page(client, make):
    fac = make.faculty()
    card = make.card(fac)
    # битый токен на публичной странице — 401, а не молчаливый аноним
    assert client.get(f"/cards/{card.id}", headers={"Authorization": "Bearer bad"}).status_code == 401
    # деактивированный пользователь воспринимается как аноним
    off = make.user(is_active=False)
    draft = make.card(fac, status="draft")
    assert client.get(f"/cards/{draft.id}", headers=make.headers(off)).status_code == 404


# ---------------------------------------------------------------- PUT /users/me
def test_update_me_changes_profile(client, make):
    user = make.user()
    r = client.put("/users/me", headers=make.headers(user), json={"full_name": "Пётр", "bio": "о себе", "avatar_url": "http://a/b.png"})
    assert r.status_code == 200
    assert (r.json()["full_name"], r.json()["bio"], r.json()["avatar_url"]) == ("Пётр", "о себе", "http://a/b.png")


def test_update_me_email_must_be_unique(client, make):
    make.user(username="taken", email="taken@example.com")
    me = make.user(username="me", email="me@example.com")
    h = make.headers(me)
    assert client.put("/users/me", headers=h, json={"email": "taken@example.com"}).status_code == 400
    assert client.put("/users/me", headers=h, json={"email": "me@example.com"}).status_code == 200  # свой же
    assert client.put("/users/me", headers=h, json={"email": "fresh@example.com"}).json()["email"] == "fresh@example.com"


def test_update_me_null_email_does_not_erase(client, make):
    me = make.user(email="keep@example.com")
    r = client.put("/users/me", headers=make.headers(me), json={"email": None, "bio": "x"})
    assert r.json()["email"] == "keep@example.com"


def test_update_me_cannot_change_role_or_faculty(client, make, db):
    fac = make.faculty()
    me = make.user()
    r = client.put("/users/me", headers=make.headers(me), json={"role": "superuser", "faculty_id": fac.id, "is_active": False})
    assert r.status_code == 200 and r.json()["role"] == "user" and r.json()["faculty_id"] is None
    db.refresh(me)
    assert me.role == "user" and me.is_active is True


def test_update_me_invalid_email(client, make):
    assert client.put("/users/me", headers=make.headers(make.user()), json={"email": "not-an-email"}).status_code == 422
