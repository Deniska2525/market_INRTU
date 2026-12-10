# -*- coding: utf-8 -*-
"""
Общий rate limiter (slowapi) для защиты от перебора паролей и спама.
Лимиты считаются по IP клиента; настоящий IP приходит от nginx в X-Forwarded-For
(см. frontend/nginx.conf и FORWARDED_ALLOW_IPS в docker-compose.yml).

По умолчанию счётчики хранятся в памяти процесса: они сбрасываются при рестарте и не
общие между воркерами. Поэтому backend запускается в ОДНОМ процессе. Для нескольких
воркеров задайте RATE_LIMIT_STORAGE=redis://host:6379.
"""
import os

from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address, storage_uri=os.getenv("RATE_LIMIT_STORAGE") or "memory://")
