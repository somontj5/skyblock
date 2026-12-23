import unittest
from unittest import mock

import bot

ACC = lambda n: {"name": n, "serial": n, "start": [], "stop": []}
CFG = {"main": ACC("main"), "farmers": [ACC("a"), ACC("b")]}
STEPS = {"collect": [{"tap": [1, 1]}], "transfer": [{"who": "main", "tap": [2, 2]}]}
H = 3600


@mock.patch.object(bot, "save_state")
@mock.patch.object(bot, "stop")
@mock.patch.object(bot, "play")
@mock.patch.object(bot, "start")
class CycleTest(unittest.TestCase):
    def test_rotation_and_transfer(self, start, play, stop, _):
        state = {}
        for i in range(8):
            bot.cycle(CFG, STEPS, state, i * 6 * H)
        names = [c.args[1]["name"] for c in start.call_args_list]
        self.assertEqual(names[:4], ["a", "b", "a", "b"])
        # за 48 ч каждый фермер ещё не дошёл до передачи
        self.assertNotIn("main", names)
        start.reset_mock()
        bot.cycle(CFG, STEPS, state, 48 * H)
        self.assertEqual([c.args[1]["name"] for c in start.call_args_list], ["a", "main"])
        self.assertEqual(state["transferred"]["a"], 48 * H)

    def test_failure_closes_and_moves_on(self, start, play, stop, _):
        play.side_effect = RuntimeError("x")
        state = {}
        with self.assertRaises(RuntimeError):
            bot.cycle(CFG, STEPS, state, 0)
        self.assertEqual(state["next"], 1)
        stop.assert_called_once()

    def test_unconfigured_steps_do_not_start(self, start, *_):
        with self.assertRaises(SystemExit):
            bot.cycle(CFG, {"collect": [{"tap": None}]}, {}, 0)
        start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
