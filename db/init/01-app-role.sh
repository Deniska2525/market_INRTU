#!/bin/sh
# Выполняется ОДИН раз, при первом создании тома с данными PostgreSQL.
# Создаёт ограниченную роль приложения и базу, которой эта роль владеет.
# Роль не суперпользователь: при взломе приложения нельзя читать чужие базы, создавать роли
# и выполнять команды на сервере БД. Владение базой нужно, чтобы приложение создавало таблицы
# при старте (до появления Alembic).
set -eu

APP_PASSWORD="$(cat /run/secrets/db_app_password)"

psql -v ON_ERROR_STOP=1 -v app_password="$APP_PASSWORD" --username "$POSTGRES_USER" --dbname postgres <<'SQL'
CREATE ROLE showcase_app LOGIN PASSWORD :'app_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
CREATE DATABASE showcase OWNER showcase_app ENCODING 'UTF8';
REVOKE ALL ON DATABASE showcase FROM PUBLIC;
SQL
