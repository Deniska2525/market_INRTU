# -*- coding: utf-8 -*-
"""
Чтение настроек из окружения. Без сторонних зависимостей (можно тестировать без установки).

Секреты: для любой переменной NAME поддерживается NAME_FILE — путь к файлу, из которого
читается значение (так работают Docker secrets: /run/secrets/...). NAME_FILE важнее NAME.
Пустое значение считается незаданным (docker-compose передаёт пустые строки для неуказанных
переменных).
"""
import os
from pathlib import Path
from typing import Optional
from urllib.parse import quote


def get_env(name: str, default: Optional[str] = None) -> Optional[str]:
    file_path = (os.getenv(f"{name}_FILE") or "").strip()
    if file_path:
        try:
            value = Path(file_path).read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise RuntimeError(f"Не удалось прочитать {name}_FILE={file_path}: {exc}") from exc
        return value or default
    value = os.getenv(name)
    if value is None:
        return default
    value = value.strip()
    return value or default


def is_production() -> bool:
    return (os.getenv("ENV") or "development").strip().lower() == "production"


def build_database_url() -> str:
    """DATABASE_URL целиком (Render и т.п.) либо сборка из DB_HOST/DB_NAME/DB_USER/DB_PASSWORD
    (docker-compose: пароль приходит из файла секрета и экранируется)."""
    url = get_env("DATABASE_URL")
    if url:
        default_ssl = "require"
    else:
        host = get_env("DB_HOST")
        name = get_env("DB_NAME")
        user = get_env("DB_USER")
        password = get_env("DB_PASSWORD")
        if not (host and name and user and password):
            raise RuntimeError(
                "База данных не настроена: задайте DATABASE_URL либо DB_HOST, DB_NAME, "
                "DB_USER и DB_PASSWORD (или DB_PASSWORD_FILE)."
            )
        port = get_env("DB_PORT", "5432")
        url = f"postgresql://{quote(user, safe='')}:{quote(password, safe='')}@{host}:{port}/{name}"
        default_ssl = get_env("DB_SSLMODE", "disable")
    if url.startswith("postgres") and "sslmode=" not in url:
        url += ("&" if "?" in url else "?") + f"sslmode={default_ssl}"
    return url
