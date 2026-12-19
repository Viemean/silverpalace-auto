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
        pages = iter(pages)
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

        def screen():
            nonlocal current
            if stop:
                self.run_loop.__globals__["check_stop"]()
            current = next(pages)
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
        with patch.dict(
            self.run_loop.__globals__,
            _linux_cmd=fake_cmd,
            STOP=Mock(exists=lambda: stop),
            sys=SimpleNamespace(argv=["coffee.py", mode]),
            time=SimpleNamespace(sleep=lambda _: None, monotonic=lambda: 100),
            screen=screen,
            match=lambda a, key: float(key in current),
            levels=lambda a: [3] * 7,
            save=lambda *args: None,
            log=lambda *args: None,
            click=lambda *xy: clicks.append(xy),
        ):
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

    def test_fast_replay_then_red_cost(self):
        pages = [{"daily", "start"}] * 3 + [{"claim3"}] * 2
        pages += [{"exit", "again"}] * 2 + [{"claim3", "red"}] * 2
        clicks = self.simulate("fast", pages, "共领奖 1 次")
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
