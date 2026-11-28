"""Настройки бота из файла bot/.env (или переменных окружения)."""
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent

env_file = BASE / ".env"
if env_file.exists():
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
# Адрес мини-приложения на GitHub Pages, например https://blackblackkk.github.io/aromatbot/
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://blackblackkk.github.io/aromatbot/").rstrip("/") + "/"
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x]
ORDERS_CHAT_ID = int(os.getenv("ORDERS_CHAT_ID") or 0) or None
DB_PATH = BASE / os.getenv("DB_PATH", "orders.db")
