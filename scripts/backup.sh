#!/usr/bin/env bash
# Резервная копия: дамп базы + загруженные изображения. Запускать на сервере из любого места:
#   ./scripts/backup.sh
# Переменные: BACKUP_DIR (по умолчанию ./backups), KEEP_DAYS (по умолчанию 14).
# Копии лежат на ТОМ ЖЕ сервере: для защиты от потери диска регулярно копируйте каталог
# backups/ на другой носитель или сервер. Бэкап, который ни разу не восстанавливали, не бэкап:
# раз в квартал проверяйте по docs/DEPLOY.md (раздел «Восстановление»).
set -euo pipefail
cd "$(dirname "$0")/.."

BACKUP_DIR="${BACKUP_DIR:-./backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"
ts="$(date +%Y%m%d-%H%M%S)"

umask 077
mkdir -p "$BACKUP_DIR"

db_file="$BACKUP_DIR/db-$ts.sql.gz"
media_file="$BACKUP_DIR/media-$ts.tar.gz"

echo "Дамп базы -> $db_file"
docker compose exec -T db pg_dump -U postgres -d showcase --no-owner | gzip > "$db_file"

echo "Изображения -> $media_file"
docker compose exec -T backend tar -C /app/data -czf - . > "$media_file"

# Проверяем, что архивы читаются (пустой или оборванный файл часто не замечают до аварии)
gzip -t "$db_file"
gzip -t "$media_file"
[ "$(stat -c %s "$db_file")" -gt 200 ] || { echo "Дамп подозрительно маленький" >&2; exit 1; }

find "$BACKUP_DIR" -maxdepth 1 -type f \( -name 'db-*.sql.gz' -o -name 'media-*.tar.gz' \) \
  -mtime +"$KEEP_DAYS" -delete

echo "Готово. Хранится копий за $KEEP_DAYS дн.:"
ls -1 "$BACKUP_DIR" | tail -n 6
