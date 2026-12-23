"""Проверка команд бота на настоящем эмуляторе Android (без игры и аккаунтов)."""
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bot  # noqa: E402
from PIL import Image  # noqa: E402

CFG = {"adb": "adb", "package": "com.android.settings", "game_load_wait": 15}
DEVICE = {"serial": "emulator-5554"}

bot.start(CFG, DEVICE)
bot.open_game(CFG, DEVICE)
bot.screenshot(CFG, DEVICE, bot.ROOT / "screen.png")

# эталон из середины экрана должен совпасть с тем же экраном
w, h = Image.open(bot.ROOT / "screen.png").size
box = [w // 4, h // 4, w // 2, h // 2]
Image.open(bot.ROOT / "screen.png").crop(tuple(box)).save(bot.ROOT / "ref.png")
assert bot.matches(CFG, DEVICE, "ref.png", box), "экран не распознан"

# спецсимволы в паролях должны доходить через shell устройства без искажений
sample = "a b'c\"d$e&f;g|h(i)%s<j>*k"
echoed = bot.adb(CFG, DEVICE, "shell", "echo", shlex.quote(sample)).decode().rstrip("\r\n")
assert echoed == sample, echoed

bot.play(CFG, [
    {"swipe": [w // 2, h * 3 // 4, w // 2, h // 4, 300]},
    {"tap": [w // 2, h // 2]},
    {"text": "{password}"},
], {"farmer": DEVICE}, {"farmer": {"password": sample}})
print("Эмулятор: OK")
