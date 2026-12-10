# -*- coding: utf-8 -*-
"""Запуск без зависимостей:  cd backend && python -m unittest discover -s tests -v"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.config import build_database_url, get_env, is_production  # noqa: E402


def _env(**kwargs):
    """Чистое окружение: без переменных, оставшихся от запуска на машине разработчика."""
    return mock.patch.dict(os.environ, kwargs, clear=True)


class GetEnv(unittest.TestCase):
    def test_plain_value_is_stripped(self):
        with _env(NAME="  value \n"):
            self.assertEqual(get_env("NAME"), "value")

    def test_empty_means_unset(self):
        # docker-compose передаёт незаданные переменные пустыми строками
        with _env(NAME=""):
            self.assertEqual(get_env("NAME", "fallback"), "fallback")
            self.assertIsNone(get_env("NAME"))

    def test_missing_uses_default(self):
        with _env():
            self.assertEqual(get_env("NAME", "d"), "d")

    def test_file_has_priority_over_plain_value(self):
        with tempfile.NamedTemporaryFile("w", suffix=".secret", delete=False, encoding="utf-8") as f:
            f.write("from-file\n")
        try:
            with _env(NAME="plain", NAME_FILE=f.name):
                self.assertEqual(get_env("NAME"), "from-file")
        finally:
            os.unlink(f.name)

    def test_empty_file_means_unset(self):
        # Пустой файл ai_api_key: ключа нет, работает запасной режим поиска
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            pass
        try:
            with _env(NAME_FILE=f.name):
                self.assertIsNone(get_env("NAME"))
        finally:
            os.unlink(f.name)

    def test_missing_file_is_an_error_not_silence(self):
        with _env(NAME_FILE="/nonexistent/secret"):
            with self.assertRaises(RuntimeError):
                get_env("NAME")


class Production(unittest.TestCase):
    def test_default_is_development(self):
        with _env():
            self.assertFalse(is_production())

    def test_production_case_insensitive(self):
        with _env(ENV=" Production "):
            self.assertTrue(is_production())


class DatabaseUrl(unittest.TestCase):
    def test_built_from_parts_with_escaping(self):
        with _env(DB_HOST="db", DB_NAME="showcase", DB_USER="app", DB_PASSWORD="p@ss:w/rd?"):
            url = build_database_url()
        self.assertEqual(url, "postgresql://app:p%40ss%3Aw%2Frd%3F@db:5432/showcase?sslmode=disable")

    def test_parts_sslmode_configurable(self):
        with _env(DB_HOST="h", DB_NAME="n", DB_USER="u", DB_PASSWORD="p", DB_SSLMODE="require", DB_PORT="6432"):
            self.assertTrue(build_database_url().endswith("@h:6432/n?sslmode=require"))

    def test_full_url_gets_require_by_default(self):
        with _env(DATABASE_URL="postgresql://u:p@host/db"):
            self.assertEqual(build_database_url(), "postgresql://u:p@host/db?sslmode=require")

    def test_full_url_with_query_is_extended_with_ampersand(self):
        with _env(DATABASE_URL="postgresql://u:p@host/db?connect_timeout=5"):
            self.assertEqual(build_database_url(), "postgresql://u:p@host/db?connect_timeout=5&sslmode=require")

    def test_explicit_sslmode_is_kept(self):
        with _env(DATABASE_URL="postgresql://u:p@host/db?sslmode=disable"):
            self.assertEqual(build_database_url(), "postgresql://u:p@host/db?sslmode=disable")

    def test_password_from_file(self):
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as f:
            f.write("filepass\n")
        try:
            with _env(DB_HOST="db", DB_NAME="n", DB_USER="u", DB_PASSWORD_FILE=f.name):
                self.assertIn("u:filepass@db", build_database_url())
        finally:
            os.unlink(f.name)

    def test_nothing_configured_fails_loudly(self):
        with _env():
            with self.assertRaises(RuntimeError):
                build_database_url()


if __name__ == "__main__":
    unittest.main()
