#!/usr/bin/env python3
"""Ротация аккаунтов Blockman GO SkyBlock на локальном эмуляторе через ADB."""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ACTIONS = {"tap", "swipe", "wait", "expect"}


def load(name, default=None):
    path = ROOT / name
    if not path.exists():
        if default is not None:
            return default
        sys.exit(f"Нет файла {name} (скопируйте из примера)")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save_state(state):
    tmp = ROOT / "state.tmp"
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(ROOT / "state.json")


def run(cmd, timeout=60):
    return subprocess.run(cmd, check=True, capture_output=True, timeout=timeout).stdout


def adb(cfg, acc, *args):
    return run([cfg["adb"], "-s", acc["serial"], *args])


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


def screenshot(cfg, acc, path):
    path.write_bytes(adb(cfg, acc, "exec-out", "screencap", "-p"))


def matches(cfg, acc, ref, box):
    from PIL import Image, ImageChops, ImageStat  # pip install pillow

    shot = ROOT / "last_screen.png"
    screenshot(cfg, acc, shot)
    now = Image.open(shot).convert("RGB").crop(tuple(box))
    want = Image.open(ROOT / ref).convert("RGB")
    if now.size != want.size:
        return False
    return sum(ImageStat.Stat(ImageChops.difference(now, want)).mean) / 3 < 12


def play(cfg, items, who):
    """who: словарь роль -> аккаунт."""
    for s in items:
        acc = who[s.get("who", "farmer")]
        if "tap" in s:
            adb(cfg, acc, "shell", "input", "tap", *map(str, s["tap"]))
        elif "swipe" in s:
            adb(cfg, acc, "shell", "input", "swipe", *map(str, s["swipe"]))
        elif "expect" in s:
            end = time.time() + s.get("timeout", 60)
            while not matches(cfg, acc, s["expect"], s["box"]):
                if time.time() > end:
                    raise RuntimeError(f"{acc['name']}: не дождались экрана {s['expect']}")
                time.sleep(3)
        time.sleep(s.get("wait", 2))


def start(cfg, acc):
    run(acc["start"])
    end = time.time() + cfg.get("boot_timeout", 300)
    while True:
        try:
            if adb(cfg, acc, "shell", "getprop", "sys.boot_completed").strip() == b"1":
                break
        except subprocess.SubprocessError:
            pass
        if time.time() > end:
            raise RuntimeError(f"{acc['name']}: эмулятор не загрузился")
        time.sleep(5)
    adb(cfg, acc, "shell", "monkey", "-p", cfg["package"],
        "-c", "android.intent.category.LAUNCHER", "1")
    time.sleep(cfg.get("game_load_wait", 45))


def stop(cfg, acc):
    try:
        run(acc["stop"])
    except (subprocess.SubprocessError, OSError) as e:
        print(f"Не удалось закрыть {acc['name']}: {e}")


def cycle(cfg, steps, state, now):
    """Один запуск: следующий фермер собирает монеты, раз в 2 дня передаёт их."""
    index = state.get("next", 0) % len(cfg["farmers"])
    farmer = cfg["farmers"][index]
    last = state.setdefault("transferred", {}).setdefault(farmer["name"], now)
    # запас 1 час, чтобы задержки планировщика не сдвигали передачу на цикл
    due = now - last >= cfg.get("transfer_every_hours", 48) * 3600 - 3600

    check_steps(steps, "collect")
    if due:
        check_steps(steps, "transfer")

    # очередь сдвигаем сразу: сломанный аккаунт не должен блокировать остальные
    state["next"] = index + 1
    save_state(state)

    started = []
    try:
        started.append(farmer)
        start(cfg, farmer)
        play(cfg, steps["collect"], {"farmer": farmer})
        print(f"{farmer['name']}: монеты собраны")
        if due:
            main = cfg["main"]
            started.append(main)
            start(cfg, main)
            play(cfg, steps["transfer"], {"farmer": farmer, "main": main})
            state["transferred"][farmer["name"]] = now
            save_state(state)
            print(f"{farmer['name']} -> {main['name']}: передача выполнена")
    finally:
        for acc in started:
            stop(cfg, acc)


def find_account(cfg, name):
    for acc in [cfg["main"], *cfg["farmers"]]:
        if acc["name"] == name:
            return acc
    sys.exit(f"Нет аккаунта {name} в config.json")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run", help="один цикл (для планировщика)")
    shot = sub.add_parser("shot", help="снимок экрана для настройки координат")
    shot.add_argument("account")
    crop = sub.add_parser("crop", help="вырезать эталон из screen.png")
    crop.add_argument("file")
    crop.add_argument("box", type=int, nargs=4, metavar="N")
    args = p.parse_args()

    if args.cmd == "crop":
        from PIL import Image
        Image.open(ROOT / "screen.png").crop(tuple(args.box)).save(ROOT / args.file)
        return

    cfg = load("config.json")
    if args.cmd == "shot":
        screenshot(cfg, find_account(cfg, args.account), ROOT / "screen.png")
        print("Сохранено: screen.png")
        return

    # не даём двум запускам идти одновременно
    lock = ROOT / "bot.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime > 3 * 3600:
        lock.unlink()
    try:
        lock.touch(exist_ok=False)
    except FileExistsError:
        sys.exit("Предыдущий запуск ещё идёт")
    try:
        cycle(cfg, load("steps.json"), load("state.json", {}), time.time())
    finally:
        lock.unlink()


if __name__ == "__main__":
    main()
