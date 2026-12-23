#!/usr/bin/env python3
"""Сбор монет в Blockman GO SkyBlock по нескольким аккаунтам через ADB."""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ACTIONS = ("tap", "swipe", "text", "wait", "expect")


def load(name, default=None):
    path = ROOT / name
    if not path.exists():
        if default is not None:
            return default
        sys.exit(f"Нет файла {name} (скопируйте из примера)")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_accounts():
    """Из переменной SKYBLOCK_ACCOUNTS (для серверов) или из accounts.json."""
    env = os.environ.get("SKYBLOCK_ACCOUNTS")
    data = json.loads(env) if env else load("accounts.json")
    farmers = data.get("farmers") or []
    if not farmers:
        sys.exit("accounts: список farmers пуст")
    names = [a.get("name") for a in farmers]
    if len(set(names)) != len(names) or not all(names):
        sys.exit("accounts: у каждого аккаунта должно быть своё name")
    for a in farmers:
        if not a.get("login") or not a.get("password"):
            sys.exit(f"accounts: у {a['name']} нет login или password")
    for a in [*farmers, data.get("main") or {}]:
        for key in ("login", "password"):
            if not (a.get(key) or "").isascii():
                sys.exit("accounts: ADB вводит только латиницу, цифры и знаки")
    return data


def save_state(state):
    tmp = ROOT / "state.tmp"
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(ROOT / "state.json")


def adb(cfg, device, *args):
    cmd = [cfg["adb"], "-s", device["serial"], *args]
    return subprocess.run(cmd, check=True, capture_output=True, timeout=60).stdout


def check_steps(steps, section):
    """Проверяет шаги до запуска эмулятора, чтобы не тапать наугад."""
    items = steps.get(section) or []
    if not items:
        sys.exit(f"steps.json: раздел '{section}' пуст")
    for i, s in enumerate(items, 1):
        keys = [k for k in s if k in ACTIONS]
        if len(keys) != 1 or s[keys[0]] is None:
            sys.exit(f"steps.json: {section}, шаг {i} не настроен: {s}")
        if keys[0] == "expect" and not (ROOT / s["expect"]).exists():
            sys.exit(f"Нет эталонной картинки {s['expect']}")
        if section == "transfer" and s.get("who") not in ("farmer", "main"):
            sys.exit(f"steps.json: transfer, шаг {i}: укажите who = farmer или main")
    # без проверки экрана можно ввести пароль не туда или отдать монеты не тому
    if section in ("login", "transfer") and not any("expect" in s for s in items):
        sys.exit(f"steps.json: в разделе '{section}' нужна проверка экрана (expect)")


def screenshot(cfg, device, path):
    path.write_bytes(adb(cfg, device, "exec-out", "screencap", "-p"))


def matches(cfg, device, ref, box):
    from PIL import Image, ImageChops, ImageStat  # pip install pillow

    shot = ROOT / "last_screen.png"
    screenshot(cfg, device, shot)
    now = Image.open(shot).convert("RGB").crop(tuple(box))
    want = Image.open(ROOT / ref).convert("RGB")
    if now.size != want.size:
        return False
    return sum(ImageStat.Stat(ImageChops.difference(now, want)).mean) / 3 < 12


def type_text(cfg, device, text):
    """Ввод строки. Пароль не должен попасть в сообщения об ошибках."""
    # "%s" для Android означает пробел, поэтому настоящие "%s" шлём двумя частями
    for part in re.split(r"(?<=%)(?=s)", text):
        try:
            adb(cfg, device, "shell", "input", "text",
                shlex.quote(part.replace(" ", "%s")))
        except subprocess.SubprocessError:
            raise RuntimeError(f"{device['serial']}: не удалось ввести текст") from None


def play(cfg, items, devices, accounts, default="farmer"):
    """devices и accounts: роль ("farmer"/"main") -> эмулятор и аккаунт."""
    for s in items:
        role = s.get("who", default)
        device = devices[role]
        for _ in range(s.get("repeat", 1)):
            if "tap" in s:
                adb(cfg, device, "shell", "input", "tap", *map(str, s["tap"]))
            elif "swipe" in s:
                adb(cfg, device, "shell", "input", "swipe", *map(str, s["swipe"]))
            elif "text" in s:
                text = s["text"]
                for key in ("login", "password"):
                    text = text.replace("{%s}" % key, accounts[role].get(key, ""))
                type_text(cfg, device, text)
            elif "expect" in s:
                end = time.time() + s.get("timeout", 60)
                while not matches(cfg, device, s["expect"], s["box"]):
                    if time.time() > end:
                        raise RuntimeError(f"{role}: не дождались экрана {s['expect']}")
                    time.sleep(3)
            time.sleep(s.get("wait", 2))


def start(cfg, device):
    """Запускает эмулятор. Пустой start: устройство уже работает."""
    if device.get("start"):
        subprocess.Popen(device["start"], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    end = time.time() + cfg.get("boot_timeout", 300)
    while True:
        try:
            if adb(cfg, device, "shell", "getprop", "sys.boot_completed").strip() == b"1":
                return
        except subprocess.SubprocessError:
            pass
        if time.time() > end:
            raise RuntimeError(f"{device['serial']}: эмулятор не загрузился")
        time.sleep(5)


def stop(cfg, device):
    if not device.get("stop"):
        return
    try:
        subprocess.run(device["stop"], check=True, capture_output=True, timeout=60)
    except (subprocess.SubprocessError, OSError) as e:
        print(f"Не удалось закрыть {device['serial']}: {e}")


def open_game(cfg, device):
    adb(cfg, device, "shell", "am", "force-stop", cfg["package"])
    adb(cfg, device, "shell", "monkey", "-p", cfg["package"],
        "-c", "android.intent.category.LAUNCHER", "1")
    time.sleep(cfg.get("game_load_wait", 45))


def report(cfg, device, name, error):
    print(f"ОШИБКА {name}: {error}")
    try:
        screenshot(cfg, device, ROOT / f"fail_{name}.png")
    except (subprocess.SubprocessError, OSError):
        pass


def cycle(cfg, steps, accounts, state):
    """Один запуск: все аккаунты по очереди. Возвращает имена с ошибками."""
    every = cfg.get("transfer_every_runs", 8)
    runs = state.get("runs", 0) + 1
    names = [a["name"] for a in accounts["farmers"]]
    # pending: кто ещё не отдал монеты (неудачная передача повторится)
    pending = set(state.get("pending", []))
    if runs % every == 0:
        pending = set(names)
    pending &= set(names)

    for section in ("login", "collect", "logout"):
        check_steps(steps, section)
    if pending:
        check_steps(steps, "main_enter")
        check_steps(steps, "transfer")

    state.update(runs=runs, pending=sorted(pending))
    save_state(state)
    print(f"Запуск {runs}" + (" с передачей монет" if pending else ""))

    devices = {"farmer": cfg["farm_emulator"], "main": cfg["main_emulator"]}
    main_account = accounts.get("main") or {}
    failed, started, main_ready = [], [], False
    try:
        started.append(devices["farmer"])
        start(cfg, devices["farmer"])

        if pending:
            try:
                started.append(devices["main"])
                start(cfg, devices["main"])
                open_game(cfg, devices["main"])
                play(cfg, steps["main_enter"], devices, {"main": main_account}, "main")
                main_ready = True
            except Exception as e:  # монеты всё равно собираем
                failed.append("main")
                report(cfg, devices["main"], "main", e)

        for acc in accounts["farmers"]:
            name = acc["name"]
            roles = {"farmer": acc, "main": main_account}
            (ROOT / "bot.lock").touch()
            try:
                open_game(cfg, devices["farmer"])
                play(cfg, steps["login"], devices, roles)
                play(cfg, steps["collect"], devices, roles)
                print(f"{name}: монеты собраны")
                if name in pending and main_ready:
                    play(cfg, steps["transfer"], devices, roles)
                    pending.discard(name)
                    state["pending"] = sorted(pending)
                    save_state(state)
                    print(f"{name}: монеты переданы")
            except Exception as e:  # один сломанный аккаунт не мешает остальным
                failed.append(name)
                report(cfg, devices["farmer"], name, e)
            finally:
                try:
                    play(cfg, steps["logout"], devices, roles)
                except Exception as e:
                    print(f"{name}: не удалось выйти из аккаунта: {e}")
    finally:
        for device in started:
            stop(cfg, device)
    return failed


def run_once():
    # не даём двум запускам идти одновременно
    lock = ROOT / "bot.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime > 3 * 3600:
        lock.unlink()
    try:
        lock.touch(exist_ok=False)
    except FileExistsError:
        sys.exit("Предыдущий запуск ещё идёт (или удалите bot.lock после сбоя)")
    try:
        return cycle(load("config.json"), load("steps.json"), load_accounts(),
                     load("state.json", {}))
    finally:
        lock.unlink(missing_ok=True)


def loop():
    """Работает сам по себе, без планировщика системы."""
    while True:
        began = time.time()
        try:
            run_once()
        except (Exception, SystemExit) as e:
            print(f"Запуск не удался: {e}")
        hours = load("config.json").get("interval_hours", 6)
        time.sleep(max(0, began + hours * 3600 - time.time()))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run", help="один запуск по всем аккаунтам")
    sub.add_parser("loop", help="запускать каждые 6 часов")
    shot = sub.add_parser("shot", help="снимок экрана для настройки координат")
    shot.add_argument("emulator", choices=["farm", "main"])
    crop = sub.add_parser("crop", help="вырезать эталон из screen.png")
    crop.add_argument("file")
    crop.add_argument("box", type=int, nargs=4, metavar="N")
    args = p.parse_args()

    if args.cmd == "crop":
        from PIL import Image
        Image.open(ROOT / "screen.png").crop(tuple(args.box)).save(ROOT / args.file)
    elif args.cmd == "shot":
        cfg = load("config.json")
        screenshot(cfg, cfg[f"{args.emulator}_emulator"], ROOT / "screen.png")
        print("Сохранено: screen.png")
    elif args.cmd == "loop":
        loop()
    elif run_once():
        sys.exit(1)


if __name__ == "__main__":
    main()
