import unittest
from collections import Counter
from unittest.mock import patch

import advise
import es_play
import campaign
import es_value
import rollout
import strategy
import market
import simulate
import pilot


class KuratiTests(unittest.TestCase):
    def test_page(self):
        for label in ('库拉蒂', '开局时，牌组中有26张月亮牌|和26张羽毛牌'):
            self.assertTrue(campaign.character_rules(label)['moon_feather'])
        self.assertEqual(campaign.character_rules('没有人物牌'),
                         dict(no_face=True, moon_feather=False))

    def test_pool(self):
        st = dict(moon_feather=True)
        pool = rollout.unseen([], st)
        self.assertEqual(Counter(c[1] for c in pool), {'M': 26, 'F': 26})
        self.assertEqual(set(Counter(pool).values()), {2})
        left = rollout.unseen(['7M','7F'], dict(st, seen=['7M']))
        self.assertEqual((len(left), left.count('7M'), left.count('7F')), (49, 0, 1))
        self.assertEqual(len(set(rollout.unseen([], {}))), 52)

    def test_first_hand(self):
        cards = 'KF QF 7M 7M 7F 6F 5M 2M'.split()
        st = dict(moon_feather=True, levels={}, knowers=[], plays=4, disc=4)
        kind, idx, result = strategy.plan(cards, st, 150)
        self.assertEqual((kind, idx, result['分数']), ('play', [3,4,5], 183))
        self.assertEqual(rollout.without(cards, ['7M']).count('7M'), 1)
        self.assertEqual(rollout.without(cards, ['7M','7M']).count('7M'), 0)

    def test_opening_redraw(self):
        cards = 'AF KM KF TM 9F 8M 4F 3M'.split()
        st = dict(levels={'三方': [60, 5]}, knowers=[dict(id='named', name='孪生之冠')],
                  plays=4, disc=4)
        self.assertEqual(strategy.plan(cards, st, 225)[0], 'play')
        st['moon_feather'] = True
        self.assertEqual(strategy.plan(cards, st, 225)[0], 'play')
        st['prefer_flush'] = True
        for plan in (strategy.plan, es_play.choose):
            act, idx, _ = plan(cards, st, 225)
            self.assertEqual(act, 'discard')
            self.assertEqual(idx, [2, 4, 6, 8])
            self.assertEqual(plan(cards, st, 200)[0], 'play')
        self.assertEqual(strategy.plan(cards, dict(st, disc=0), 225)[0], 'play')
        st['knowers'].append(dict(id='named', name='金月之冠'))
        self.assertEqual(strategy.plan(cards, st, 1000)[1], [1, 3, 5, 7])

    def test_real_flush_with_pair(self):
        st = dict(moon_feather=True, levels={'同族': [65, 9]},
                  knowers=[dict(id='named', name='孪生之冠')], plays=4, disc=4)
        cards = 'QM JM JF 9M 8M 8M 8F 5F'.split()
        kind, idx, best = strategy.plan(cards, st, 1650)
        self.assertEqual((kind, idx, best['分数']), ('play', [1,2,4,5,6], 1440))
        self.assertEqual(advise.evaluate(best['出牌'], dict(st, moon_feather=False))['分数'], 990)

    def test_improve_flush_without_losing_it(self):
        cards = 'AM KM QM 8M 4M 7F 5F 2F'.split()
        st = dict(moon_feather=True, prefer_flush=True, plays=4, disc=4, levels={}, knowers=[])
        for plan in (strategy.plan, es_play.choose):
            self.assertEqual(plan(cards, st, 570)[:2], ('discard', [6,7,8]))
            self.assertEqual(plan(cards, st, 558)[0], 'play')
        st.update(disc=3, knowers=[dict(id='kuxiu', name='苦修')])
        self.assertEqual(strategy.plan(cards, st, 570)[0], 'play')

    def test_probes(self):
        for two_suits, expected in [(True, 'MF'), (False, 'MRSF')]:
            hands = es_value.probe_hands(8, 4, 4, 16, False, two_suits)
            self.assertEqual({c[1] for hand in hands for c in hand}, set(expected))

    def test_duplicate_win_page_does_not_grow_twice(self):
        st = dict(cur_round='10/12', disc=4, knowers=[dict(name='苦修')])
        page = [dict(t='剩余出牌次数')]
        with patch.object(advise, 'load_state', return_value=st), patch.object(pilot, 'save'), \
             patch.object(pilot, 'check'), patch.object(pilot, 'click'), patch.object(pilot, 'log'), \
             patch.object(pilot.look, 'look', side_effect=[(page,), (page,), ([dict(t='结算')],)]):
            pilot.run()
        self.assertEqual(st['knowers'][0]['mult'], 1.3)

    def test_simulated_refresh_prices(self):
        cfg = simulate.parser().parse_args(['--moon-feather', '--money', '50', '--reroll', '4'])
        run = simulate.Run(cfg, 1)
        with patch.object(run, 'draw_shop', return_value=[None]*4):
            run.shop()
        self.assertEqual(run.money, 50 - 4 - 5 - 6)

    def test_shop_trial_is_opt_in(self):
        ls = simulate.screen([dict(name='同心拉格', desc='提升同族等级'), dict(name='同盟', desc='')])
        st = dict(knowers=[], moon_feather=True)
        self.assertEqual([row[1] for row in market.offers(st, ls)], ['同盟'])
        self.assertEqual([row[1] for row in market.offers(dict(st, focus_shop=True), ls)], ['同心拉格'])

    def test_stop_at_three(self):
        page = [dict(t='挑战'), dict(t='已通关3/3')]
        with patch.object(campaign, 'watchdog'), patch.object(campaign, 'f8', return_value=False), \
             patch.object(campaign.sys, 'argv', ['test', '--one-character']), \
             patch.object(campaign.look, 'look', return_value=(page,)), \
             patch.object(campaign, 'log'), patch.object(campaign, 'click') as click:
            campaign._main()
            click.assert_not_called()
