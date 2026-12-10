#!/usr/bin/env bash
# Создаёт каталог secrets/ со случайными секретами. Существующие файлы не перезаписывает
# (иначе потеряете пароль БД и доступ к данным); перезапись: ./scripts/gen-secrets.sh --force
set -euo pipefail
cd "$(dirname "$0")/.."

FORCE=0
[ "${1:-}" = "--force" ] && FORCE=1

command -v openssl >/dev/null || { echo "Нужен openssl" >&2; exit 1; }

mkdir -p secrets
chmod 700 secrets   # посторонние пользователи сервера каталог не откроют

make_secret() {  # имя, длина в байтах
  local file="secrets/$1"
  if [ -s "$file" ] && [ "$FORCE" -ne 1 ]; then
    echo "  оставлен без изменений: $file"
    return
  fi
  ( umask 077; openssl rand -hex "$2" > "$file" )
  chmod 644 "$file"   # см. ниже
  echo "  создан: $file"
}

echo "Секреты:"
make_secret db_password 24          # суперпользователь PostgreSQL (бэкапы, администрирование)
make_secret db_app_password 24      # роль приложения showcase_app
make_secret secret_key 32           # подпись JWT
make_secret superuser_password 16   # пароль первого суперадмина (32 символа)

# Ключ нейросети задаёте вы сами. Пустой файл = запасной режим поиска без нейросети.
if [ ! -e secrets/ai_api_key ]; then
  : > secrets/ai_api_key
  chmod 644 secrets/ai_api_key
  echo "  создан пустой: secrets/ai_api_key (впишите ключ, если он есть)"
fi

# Почему 644, а не 600: Docker монтирует файл секрета как есть, а процессы в контейнерах
# работают под другими uid (backend: 10001, postgres: 70). Файл с правами 600 им не откроется.
# Защита обеспечивается каталогом secrets/ (700): никто, кроме владельца и root, не дойдёт до файлов.

echo
echo "Пароль суперадмина (логин из SUPERUSER_USERNAME в .env, по умолчанию admin):"
echo "  cat secrets/superuser_password"
echo "Смените его после первого входа. Хранить копию секретов нужно отдельно от сервера."
