# -*- coding: utf-8 -*-
"""Единый источник текущего времени.

В базе хранится «наивное» время UTC (так было с datetime.utcnow()). Сам datetime.utcnow()
в Python 3.12 объявлен устаревшим, а разбросанные по коду вызовы нельзя подменить в тестах.
Теперь все модули зовут clock.utcnow() через атрибут модуля, и тест может заморозить время:
monkeypatch.setattr(\"app.clock.utcnow\", lambda: ...).
"""
from datetime import datetime, timezone


def utcnow() -> datetime:
    """Текущее время UTC без tzinfo (формат, в котором оно лежит в базе)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
