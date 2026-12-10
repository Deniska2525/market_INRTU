#!/usr/bin/env bash
# Восстановление из резервной копии. ЗАМЕНЯЕТ текущие данные.
#   ./scripts/restore.sh backups/db-20261210-030000.sql.gz [backups/media-20261210-030000.tar.gz]
set -euo pipefail
cd "$(dirname "$0")/.."

DB_DUMP="${1:-}"
MEDIA_ARCHIVE="${2:-}"
[ -f "$DB_DUMP" ] || { echo "Использование: $0 db-дамп.sql.gz [media-архив.tar.gz]" >&2; exit 1; }

echo "Будут ПОЛНОСТЬЮ заменены база и (если указан архив) изображения."
read -r -p "Введите YES для продолжения: " answer
[ "$answer" = "YES" ] || { echo "Отменено"; exit 1; }

echo "Останавливаю сайт и backend…"
docker compose stop web backend

echo "Пересоздаю базу…"
docker compose exec -T db psql -U postgres -d postgres -v ON_ERROR_STOP=1 \
  -c "DROP DATABASE IF EXISTS showcase" \
  -c "CREATE DATABASE showcase OWNER showcase_app ENCODING 'UTF8'"

echo "Загружаю дамп (от имени showcase_app: объекты получают правильного владельца)…"
gunzip -c "$DB_DUMP" | docker compose exec -T db psql -U showcase_app -d showcase -v ON_ERROR_STOP=1 -q

if [ -n "$MEDIA_ARCHIVE" ]; then
  [ -f "$MEDIA_ARCHIVE" ] || { echo "Нет файла $MEDIA_ARCHIVE" >&2; exit 1; }
  echo "Восстанавливаю изображения…"
  # backend остановлен, поэтому запускаем одноразовый контейнер с тем же томом и образом
  docker compose run --rm --no-deps -T --entrypoint sh backend -c \
    'find /app/data -mindepth 1 -delete && tar -C /app/data -xzf -' < "$MEDIA_ARCHIVE"
fi

echo "Запускаю сервисы…"
docker compose up -d backend web
echo "Готово. Проверьте: docker compose ps и вход на сайт."
