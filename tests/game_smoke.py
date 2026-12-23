"""Проверка: ставится и запускается ли Blockman GO на эмуляторе (без входа в аккаунты)."""
import glob
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bot  # noqa: E402

CFG = {"adb": "adb", "package": "com.sandboxol.blockymods", "game_load_wait": 30}
DEVICE = {"serial": "emulator-5554"}
OUT = bot.ROOT / "shots"
OUT.mkdir(exist_ok=True)

bot.start(CFG, DEVICE)
subprocess.run(["adb", "install-multiple", "-g", *glob.glob("apk/*.apk")], check=True, timeout=900)
bot.open_game(CFG, DEVICE)
try:
    for i in range(6):
        bot.screenshot(CFG, DEVICE, OUT / f"{i}.png")
        time.sleep(30)
    pid = bot.adb(CFG, DEVICE, "shell", f"pidof {CFG['package']} || true").strip()
finally:
    (OUT / "crash.log").write_bytes(bot.adb(CFG, DEVICE, "logcat", "-d", "-b", "crash"))
assert pid, "игра закрылась, смотрите crash.log"
print("Игра запущена. Проверьте снимки экрана в артефактах.")
