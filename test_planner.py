from copy import deepcopy
import unittest

import market
import planner
from privacy import scrub


class PlannerTests(unittest.TestCase):
    def test_cap_and_last_round(self):
        self.assertGreater(planner.coin_value(24, 5), planner.coin_value(23, 5))
        self.assertEqual(planner.coin_value(25, 5), 0)
        self.assertEqual(planner.coin_value(4, 0), 0)

    def test_lager_filter(self):
        rows = [(1, name) for name in ('双射之冠', '琥珀拉格', '同心拉格', '三花拉格')]
        self.assertEqual(market.select_lagers({}, rows), rows[:2])
        st = {'played': {'同族': 4, '三方': 2, '成对': 1}}
        self.assertEqual(market.select_lagers(st, rows), [rows[0], *rows[2:]])

    def test_replay_and_classic_isolation(self):
        cards = 'AM KR KF TS 7R 6M 3R 3S'.split()
        st = dict(plays=3, disc=3, seen=[], levels={}, knowers=[], cur_round='4/14', money=9)
        before = deepcopy(st)
        action = planner.choose(cards, st, 1500)
        self.assertEqual(action, planner.choose(cards, st, 1500))
        self.assertEqual(st, before)
        self.assertTrue(1 <= len(set(action[1])) == len(action[1]) <= 5)
        self.assertEqual(planner.choose(cards, dict(st, plays=1, disc=0), 1500)[0], 'play')

    def test_duplicate_suit_deck_never_draws_five_of_a_kind(self):
        # 双花色重复牌组（如两张 KM）不应在模拟牌库里补出 5 张 K 触发 ValueError
        cards = 'KM KM QM TF 7F 5F 4M 2F'.split()
        st = dict(
            plays=4, disc=3, seen='QF 9F 9F 8F 2F'.split(),
            levels={'双发': [60, 4], '连环': [70, 7]},
            knowers=[{'id': 'named', 'name': '偶合之冠', 'paid': 4, 'fated': False}],
            cur_round='4/14', money=16, no_face=False,
        )
        action = planner.choose(cards, st, 1100)
        self.assertIn(action[0], ('play', 'discard'))
        self.assertTrue(1 <= len(set(action[1])) == len(action[1]) <= 5)

    def test_take_out_preserves_unpicked_duplicate(self):
        import rollout
        self.assertEqual(rollout.take_out(['KM', 'KM', 'QM', '4M'], ('KM',)), ['KM', 'QM', '4M'])
        self.assertEqual(rollout.take_out(['KM', 'KM', 'QM'], ('KM', 'KM')), ['QM'])

    def test_scrub(self):
        for prefix in ('UID', '引D', 'U丨D', 'JID', ''):
            self.assertNotIn('123456789', scrub(prefix + ' 123456789'))
        self.assertEqual(scrub('14/14 37500'), '14/14 37500')
