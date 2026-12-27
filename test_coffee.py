"""Exercise coffee loops with simulated screens and no game input."""
import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np


class CoffeeLoopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os

        cwd = os.getcwd()
        try:
            cls.run_loop = staticmethod(runpy.run_path(str(Path(__file__).parent / "coffee/coffee.py"))["run"])
        finally:
            os.chdir(cwd)

    def simulate(self, mode, pages, reason, stop=False):
        clicks = []
        self.taps = []
        self.keys = Mock()
        pages = iter(pages)
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

        def key_event(vk, scan, down):
            self.keys(vk, scan, down)
            if vk == 32 and down and isinstance(current, dict) and "cup" in current:
                self.taps.append(current["cup"])

        def screen():
            nonlocal current
            if stop:
                self.run_loop.__globals__["check_stop"]()
            current = next(pages)
            if "next" in current:
                frame[976:1000, 1650:1720, 1] = 255
            if "daily" in current:
                frame[:, 50:58, 1] = 255
            if "red" in current:
                frame[925:952, 1332:1362, 2] = 255
            return frame

        def fake_cmd(cmd):
            if cmd.get("op") == "ping":
                return {"ok": True, "vk": True, "ei": True}
            return {"ok": True}

        current = ()
        clock = iter(range(100, 100000, 2))
        with patch.dict(
            self.run_loop.__globals__,
            _linux_cmd=fake_cmd,
            _key=key_event,
            STOP=Mock(exists=lambda: stop),
            sys=SimpleNamespace(argv=["coffee.py", *mode.split()]),
            time=SimpleNamespace(sleep=lambda _: None, monotonic=lambda: next(clock) if "slow" in current else 100),
            screen=screen,
            match=lambda a, key: float(key in current),
            heat_ready=lambda a: "no_mark" not in current,
            order=lambda a, step: [0],
            selected=lambda a, step: [0],
            levels=lambda a: [3] * 7,
            save=lambda *args: None,
            log=lambda *args: None,
            click=lambda *xy: clicks.append(xy),
        ):
            if reason is None:
                self.run_loop()
            else:
                with self.assertRaisesRegex(SystemExit, reason):
                    self.run_loop()
        return clicks

    def test_peak_many_replays_then_red_cost(self):
        reward = {"claim3"}
        received = {"exit", "again"}
        pages = [reward] + [reward, reward, received, received] * 1800
        pages += [{"claim3", "red"}] * 2
        self.assertEqual(self.simulate("peak", pages, "共领奖 1800 次"),
                         [(1298, 988), (1213, 988)] * 1800)

    def test_fast_three_cups_tap_once_and_replay(self):
        pages = [{"daily", "start"}] * 3
        run = []
        for i in range(3):
            run += [{"beans", "next"}, {"mix", "next"}, {"mix", "next"},
                    {"heat", "no_mark"}, {"heat": True, "cup": i}, set(), {"heat"}]
        run += [{"beans"}, set(), {"paused"}, {"endrun"}]
        pages += run + [{"claim3"}] * 2 + [{"exit", "again"}] * 2
        pages += run + [{"claim3", "red"}] * 2
        clicks = self.simulate("fast3", pages, "共领奖 1 次")
        actions = [(1610, 988)] * 6 + [(191, 985), (1131, 640)]
        self.assertEqual(clicks, [(230, 248 + 4 * 106.67), (1666, 933)]
                         + actions + [(1298, 988), (1213, 988)] + actions)
        self.assertEqual(self.taps, [0, 1, 2] * 2)
        space = [(32, 57, True), (32, 57, False)]
        esc = [(27, 1, True), (27, 1, False)]
        self.assertEqual([c.args for c in self.keys.call_args_list], (space * 3 + esc) * 2)

    def test_original_fast_keeps_five_cups_and_precise_heat(self):
        pages = [{"daily", "start"}] * 3
        pages += [{"beans", "next"}, {"mix", "next"}, {"heat"}] * 5
        pages += [{"beans"}, set(), {"paused"}, {"endrun"}]
        pages += [{"claim3"}] * 2 + [{"exit", "again"}] * 2
        with patch.dict(self.run_loop.__globals__, heat=Mock()) as env:
            clicks = self.simulate("fast --once", pages, None)
            self.assertEqual(env["heat"].call_count, 5)
        self.assertEqual(clicks[0], (230, 248 + 6 * 106.67))
        self.assertEqual(clicks.count((1610, 988)), 10)
        self.assertEqual(self.taps, [])

    def test_once_stops_after_reward(self):
        pages = [{"daily", "start"}] * 3 + [{"claim3"}] * 2 + [{"exit", "again"}] * 2
        self.assertEqual(self.simulate("fast3 --once", pages, None)[2:], [(1298, 988)])

    def test_fast_heat_retries_only_once_when_stuck(self):
        pages = [{"daily", "start"}] * 3 + [{"beans", "next"}, {"mix", "next"}]
        pages += [{"heat": True, "slow": True, "cup": 0}] * 4
        pages += [{"claim3", "red"}] * 2
        self.simulate("fast3", pages, "共领奖 0 次")
        self.assertEqual(self.taps, [0, 0])

    def test_fast_stuck_pause_stops(self):
        pages = [{"daily", "start"}] * 3 + [{"beans", "next"}, {"mix", "next"}] * 3
        pages += [{"beans"}, set()] + [{"paused", "slow"}] * 4
        clicks = self.simulate("fast3", pages, "退出经营未生效")
        self.assertEqual(clicks.count((191, 985)), 3)

    def test_fast_replay_then_red_cost(self):
        pages = [{"daily", "start"}] * 3 + [{"claim3"}] * 2
        pages += [{"exit", "again"}] * 2 + [{"claim3", "red"}] * 2
        clicks = self.simulate("fast3", pages, "共领奖 1 次")
        self.assertEqual(clicks[2:], [(1298, 988), (1213, 988)])

    def test_fast_refill_does_not_count_as_reward(self):
        pages = [{"daily", "start"}] * 3 + [{"claim3"}] * 2 + [{"refill"}] * 2
        clicks = self.simulate("fast", pages, "共领奖 0 次")
        self.assertEqual(clicks[2:], [(1298, 988), (788, 763)])

    def test_peak_menu_mismatch_stops_before_start(self):
        pages = [{"peak", "peakstart"}] * 2
        self.assertEqual(self.simulate("peak", pages, "开局界面与模板不符"), [])

    def test_unverified_reward_layout(self):
        for mode, menu in [("fast", [{"daily", "start"}] * 3),
                           ("peak", [{"peak", "peakstart", "two"}] * 2)]:
            clicks = self.simulate(mode, menu + [{"claim", "cost"}], "无法核对")
            self.assertNotIn((1205, 990), clicks)

    def test_stop_flag_halts_loop(self):
        self.assertEqual(self.simulate("fast", [], "已停止", stop=True), [])


if __name__ == "__main__":
    unittest.main()
