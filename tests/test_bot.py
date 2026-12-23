import subprocess
import unittest
from unittest import mock

import bot
import make_accounts

CFG = {"adb": "adb", "package": "p",
       "farm_emulator": {"serial": "farm"}, "main_emulator": {"serial": "main"}}
ACCOUNTS = {"farmers": [{"name": n, "login": n, "password": "secret"} for n in "ab"]}
STEPS = {s: [{"tap": [1, 1]}] for s in ("login", "collect", "logout", "main_enter", "transfer")}


@mock.patch.object(bot, "check_steps")
@mock.patch.object(bot, "save_state")
@mock.patch.object(bot, "report")
@mock.patch.object(bot, "stop")
@mock.patch.object(bot, "open_game")
@mock.patch.object(bot, "play")
@mock.patch.object(bot, "start")
class CycleTest(unittest.TestCase):
    def test_every_run_all_accounts_eighth_transfers(self, start, play, *_):
        state = {}
        for _run in range(7):
            bot.cycle(CFG, STEPS, ACCOUNTS, state)
        self.assertEqual({c.args[1]["serial"] for c in start.call_args_list}, {"farm"})
        self.assertEqual(play.call_count, 7 * 2 * 3)
        start.reset_mock()
        play.reset_mock()
        bot.cycle(CFG, STEPS, ACCOUNTS, state)
        self.assertEqual([c.args[1]["serial"] for c in start.call_args_list], ["farm", "main"])
        self.assertEqual(sum(c.args[1] is STEPS["transfer"] for c in play.call_args_list), 2)
        self.assertEqual(state["pending"], [])

    def test_failed_transfer_is_retried(self, start, play, *_):
        def fail_a(cfg, items, devices, accounts, *rest):
            if items is STEPS["transfer"] and accounts["farmer"]["name"] == "a":
                raise RuntimeError("x")
        play.side_effect = fail_a
        state = {"runs": 7}
        self.assertEqual(bot.cycle(CFG, STEPS, ACCOUNTS, state), ["a"])
        self.assertEqual(state["pending"], ["a"])
        play.side_effect = None
        bot.cycle(CFG, STEPS, ACCOUNTS, state)
        self.assertEqual(state["pending"], [])

    def test_main_emulator_failure_does_not_block_collect(self, start, play, *_):
        start.side_effect = lambda cfg, d: (_ for _ in ()).throw(RuntimeError()) \
            if d["serial"] == "main" else None
        state = {"runs": 7}
        self.assertEqual(bot.cycle(CFG, STEPS, ACCOUNTS, state), ["main"])
        self.assertEqual(sum(c.args[1] is STEPS["collect"] for c in play.call_args_list), 2)
        self.assertEqual(state["pending"], ["a", "b"])


class AccountsTest(unittest.TestCase):
    def test_25_accounts(self):
        names = [a["login"] for a in make_accounts.build("x")["farmers"]]
        self.assertEqual(len(set(names)), 25)
        self.assertEqual(names[:2] + names[-1:], ["qwertybg01", "qwertybg02", "qwertybg025"])


class SafetyTest(unittest.TestCase):
    def test_password_not_in_error(self):
        error = subprocess.CalledProcessError(1, ["input", "text", "secret"])
        with mock.patch.object(bot, "adb", side_effect=error):
            with self.assertRaises(RuntimeError) as ctx:
                bot.type_text(CFG, CFG["farm_emulator"], "secret")
        self.assertNotIn("secret", str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)

    def test_unconfigured_or_unchecked_steps_rejected(self):
        for steps in ({"login": [{"tap": None}]}, {"login": [{"tap": [1, 1]}]}):
            with self.assertRaises(SystemExit):
                bot.check_steps(steps, "login")


if __name__ == "__main__":
    unittest.main()
