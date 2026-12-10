"""
Ручной запуск подготовки базы (таблицы, колонки, начальные данные).

При обычной работе через docker-compose делать это НЕ нужно: приложение выполняет
тот же код (app/bootstrap.py) при каждом старте, идемпотентно.

    python init_db.py
"""
from app.bootstrap import bootstrap_database

bootstrap_database()
print("Готово.")
