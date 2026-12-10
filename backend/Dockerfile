FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=100 \
    PIP_RETRIES=10

WORKDIR /app

# Приложение работает не от root: при взломе процесса у атакующего нет прав на систему контейнера.
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app

# Слой с зависимостями кешируется, пока requirements.txt не меняется
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY --chown=app:app . .
# Каталог загрузок: при монтировании пустого именованного тома права берутся отсюда
RUN mkdir -p /app/data/media && chown -R app:app /app/data

USER app

EXPOSE 8000

# По умолчанию доверяем X-Forwarded-For только от localhost. Там, где backend доступен лишь
# через свой прокси (docker-compose, Render), FORWARDED_ALLOW_IPS задаётся явно в конфигурации
# развёртывания. Без правильного значения лимиты частоты считались бы по адресу прокси.
ENV FORWARDED_ALLOW_IPS=127.0.0.1

# Процесс жив? (Готовность БД проверяет /ready, это задача мониторинга, а не перезапуска.)
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=5 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.getenv('PORT','8000'), timeout=3)"

# Один процесс: лимиты частоты хранятся в памяти процесса (см. app/rate_limit.py).
# Хостинг (Render) передаёт порт в переменной PORT; иначе 8000.
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
