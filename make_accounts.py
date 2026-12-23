#!/usr/bin/env python3
"""Создаёт accounts.json с аккаунтами qwertybg01...qwertybg025 (пароль спросит сам)."""
import getpass
import json

import bot

# Как в примерах "01, 02, 03 ... 025": ноль перед любым номером (10-й = qwertybg010).
# Если на самом деле qwertybg10, замените на "qwertybg{:02d}".
TEMPLATE = "qwertybg0{}"
COUNT = 25


def build(password, main_login="", main_password=""):
    farmers = [{"name": TEMPLATE.format(n), "login": TEMPLATE.format(n), "password": password}
               for n in range(1, COUNT + 1)]
    return {"main": {"login": main_login, "password": main_password}, "farmers": farmers}


if __name__ == "__main__":
    path = bot.ROOT / "accounts.json"
    if path.exists():
        raise SystemExit("accounts.json уже есть, удалите его, чтобы создать заново")
    data = build(getpass.getpass("Пароль фарм-аккаунтов: "))
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Готово: {COUNT} аккаунтов в {path}")
