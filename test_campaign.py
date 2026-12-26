import unittest
from unittest.mock import patch
import campaign as c

def screen(*names):
    return [dict(t=name,cx=1600+i*30,cy=60 if i==0 else 980) for i,name in enumerate(names)]


class RewardTests(unittest.TestCase):
    def run_pages(self, *pages):
        with patch.object(c, 'f8', return_value=False), patch.object(c,'watchdog'), \
             patch.object(c.sys,'argv',['test','--one','--rewards']), \
             patch.object(c.look,'look', side_effect=[(p,) for p in pages]), \
             patch.object(c,'log'), patch.object(c,'click') as click, \
             patch.object(c.pilot,'run', side_effect=AssertionError('fell through to pilot.run')), \
             patch.object(c,'new_run'):
            c._main()
            return [call.args[0] for call in click.call_args_list]

    def test_low(self):
        self.assertEqual(self.run_pages(screen('4/300','竞秘失败','重新挑战','领取奖励')), [])
        self.assertEqual(self.run_pages(screen('0/300','跳过','领取奖励')), [1630])
        self.assertEqual(self.run_pages(screen('0/300','跳过并退出','领取奖励')), [1630])
        self.assertEqual(self.run_pages(screen('0/300','跳过并退出','重新挑战','领取奖励')), [])
        self.assertEqual(
            self.run_pages(screen('红藤尽头','结算'), screen('0/300','跳过并退出','重新挑战','领取奖励')),
            [c.FIX['结算'][0], 1630],
        )

    def test_enough(self):
        self.assertEqual(self.run_pages(screen('5/300','跳过','领取奖励'),
                                        screen('结算','退出','重新挑战')), [1660])

    def test_cancel_only(self):
        page=screen('未知','跳过','领取奖励')
        self.assertEqual(self.run_pages(page,screen('购买铁币','取消','确认'),page),[1660,1630,1630])
        self.assertEqual(self.run_pages(page,screen('补充','确认')),[1660])


class NoProgressTests(unittest.TestCase):
    """A page nobody recognises must end in a STOP line, not loop forever; a short pause must not stop."""
    def run_idle(self, step):
        clock = iter(range(0, 10**6, step))
        page = screen('未知页面')
        with patch.object(c, 'f8', return_value=False), patch.object(c, 'watchdog'), \
             patch.object(c.sys, 'argv', ['test']), \
             patch.object(c.look, 'look', return_value=(page,)), \
             patch.object(c, 'log') as log, patch.object(c, 'click'), \
             patch.object(c.pilot, 'run') as run, patch.object(c, 'new_run'), \
             patch.object(c.time, 'monotonic', side_effect=lambda: next(clock)), \
             patch.object(c.time, 'sleep'):
            c._main()
            return [' '.join(map(str, call.args)) for call in log.call_args_list], run.call_count

    def test_stops_after_long_idle(self):
        lines, _ = self.run_idle(20)
        self.assertTrue(lines[-1].startswith('STOP 页面一直没有进展'), lines[-3:])

    def test_not_before_90s(self):  # 1 s per pass: 5 idle passes alone must not stop it
        lines, calls = self.run_idle(1)
        self.assertGreater(calls, 30)
        self.assertTrue(lines[-1].startswith('STOP 页面一直没有进展'))


if __name__=='__main__':
    unittest.main()
