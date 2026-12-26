import unittest
import strategy


class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.state = dict(knowers=[dict(id='double', name='双射之冠', red=16)],
                          levels={}, plays=2, disc=0, seen=[])

    def test_rose_viii_alliance_flush_pair(self):
        from advise import evaluate
        self.state.update(offline_eval=True, levels={'同族': [125, 21]}, knowers=[
            dict(id='named', name='节俭', joy=1.5),
            dict(id='alliance', name='同盟'),
            dict(id='named', name='饱和集', red=32),
            dict(id='named', name='孪生之冠'),
            dict(id='named', name='二进之冠')])
        for red, hand, expected in [(32, 'QF TF 7S 3S 2F', 15660),
                                    (36, 'AS AF KS 6F 4F', 20878),
                                    (40, 'AM 8M 8R 5M 2R', 21442)]:
            self.state['knowers'][2]['red'] = red
            result = evaluate(hand.split(), self.state, discards=3)
            self.assertEqual(result['牌型'], '同族')
            self.assertEqual(result['分数'], expected)

    def test_afu_iii_fractional_score(self):
        from advise import evaluate
        self.state.update(offline_eval=True, levels={'同族': [80, 12]}, knowers=[
            dict(id='named', name='血蔷之冠', joy=1.5),
            dict(id='named', name='孪生之冠'),
            dict(id='named', name='饱和集', red=20)])
        result = evaluate('JR 6R 5R 4R 2R'.split(), self.state, discards=0)
        self.assertEqual(result['传闻'] * result['可信度'], 6901.5)
        self.assertEqual(result['分数'], 18988 - 12087)
        del self.state['offline_eval']
        live = evaluate('JR 6R 5R 4R 2R'.split(), self.state, discards=0)
        self.assertEqual(live['分数'], 6902)

    def test_late_shop_with_three_empty_slots(self):
        import market
        st = dict(offline_eval=True,cur_round='11/14', slots=6, knowers=[{}] * 3)
        self.assertTrue(market.should_reroll(st, 16, 2))
        self.assertFalse(market.should_reroll(st, 16, 2, refreshed=True))
        self.assertFalse(market.should_reroll(st, 16, 2, count_known=False))
        self.assertFalse(market.should_reroll(st, 14, 2))
        self.assertFalse(market.should_reroll(st, 16, 3))
        self.assertFalse(market.should_reroll(dict(st, slots=5), 16, 2))
        self.assertFalse(market.should_reroll(dict(st, cur_round='10/14'), 16, 2))
        self.assertTrue(market.should_reroll(dict(st, cur_round='1/14'), 23, 0))

    def test_take_guaranteed_win(self):
        cards = 'AS 9M 8M AM JM 7M 3R 9R'.split()
        action, _, choice = strategy.plan(cards, self.state, 2090)
        self.assertEqual(action, 'play')
        self.assertEqual(choice['分数'], 2090)

    def test_stage_four(self):
        import market
        self.state.update(cur_round="3/14", knowers=[], disc=2, plays=4)
        offers = [dict(t=name,cx=x,cy=y) for name,x,y in [
            ("二进之冠",1186,309), ("溢流",646,531), ("升格",1186,531)]]
        rows = market.offers(self.state, offers)
        self.assertEqual([r[1] for r in rows], ["二进之冠"])
        cards = "AR AF KM KR QM 6S 5R 5F".split()
        self.assertEqual(strategy.plan(cards,self.state,1100)[0], "discard")
        self.state["knowers"].append(rows[0][-1])
        self.assertEqual(strategy.plan(cards,self.state,1100)[2]["分数"], 884)

    def test_round_seven_modifier_order(self):
        import advise
        self.state['knowers']=[dict(id='named',name=n) for n in ('上流阶层','加冕','饱和集','首秀')]
        self.state['knowers'][2]['red']=4
        self.state['knowers'][3]['joy']=1.5
        self.assertEqual(advise.evaluate(['QS'],self.state)['分数'],900)

    def test_lager_at_full_capacity(self):
        import market
        self.state.update(cur_round='7/14', slots=1, played={'散证':10})
        rows=market.offers(self.state,[dict(t='孤独拉格',cx=646,cy=309),
                                      dict(t='提升散证等级',cx=646,cy=365)])
        self.assertEqual(rows[0][1],'孤独拉格')
        self.assertIsNone(rows[0][-1])

    def test_last_discard(self):
        self.state.update(plays=1, disc=1)
        cards = 'AS AM AR 9M 9R 7M 3R 2F'.split()
        action, drop, _ = strategy.plan(cards, self.state, 50000)
        self.assertEqual(action, 'discard')
        self.assertTrue(1 <= len(drop) <= 5)
        self.assertTrue(set(drop) <= set(range(1, 9)))

    def test_low_ace_straight_and_skip(self):
        import advise, score
        self.assertEqual(score.classify(['AM', '2R', '3S', '4F', '5M']), '连环')
        self.assertEqual(score.classify(['AM', '2M', '3M', '4M', '5M']), '族中秘闻')
        st = dict(knowers=[dict(id='named', name='跳跃')], levels={}, plays=4, disc=3, seen=[])
        self.assertEqual(advise.evaluate(['AM', '3R', '4S', '5F', '6M'], st)['牌型'], '连环')
        self.assertEqual(advise.evaluate(['AM', '3M', '5M', '7M', '9M'], st)['牌型'], '族中秘闻')

    def test_per_card_joy_and_cunning_kuxiu_order(self):
        import advise
        # 单牌愉悦(x1.5)先于单牌知情者(+4): (1 * 1.5) + 4 = 5.5
        st_card = dict(knowers=[dict(id='named', name='偶合之冠')], levels={}, plays=4, disc=3, seen=[])
        self.assertEqual(advise.evaluate(['8M'], st_card, joy=('8M',))['可信度'], 5.5)
        # 带狡猾(+10)的苦修(x2): 先自身乘 2 再加 10 -> (1 * 2) + 10 = 12
        st_joker = dict(knowers=[dict(id='kuxiu', name='苦修', mult=2.0, red=10)], levels={}, plays=4, disc=3, seen=[])
        self.assertEqual(advise.evaluate(['AS'], st_joker)['可信度'], 12.0)

    def test_chujun_resolves_in_joker_phase(self):
        import advise
        # 还原实局得分：Lv5 连环 + 顺与从(狡猾)在左 + 储君之冠(狡猾) + 同谋(狡猾) + 双射之冠 -> 22600
        st = dict(
            knowers=[
                dict(id='named', name='顺与从', red=10),
                dict(id='named', name='储君之冠', red=10),
                dict(id='named', name='同谋', red=10),
                dict(id='named', name='双射之冠'),
            ],
            levels={'连环': (160, 16)}, plays=3, disc=3, seen=[],
        )
        self.assertEqual(advise.evaluate(['AR', 'KM', 'QS', 'JR', 'TM'], st)['分数'], 22600)

    def test_late_last_stand_without_multiplier(self):
        import market
        st = dict(
            cur_round='9/14', slots=6,
            knowers=[dict(id='named', name=n) for n in ('跳跃', '辐射', '特权', '节俭')],
            played={},
        )
        offers = [dict(t='最后一战', cx=646, cy=309), dict(t='罕见', cx=750, cy=309)]
        rows = market.offers(st, offers)
        self.assertEqual([r[1] for r in rows], ['最后一战'])

    def test_early_lager_restraint_without_knowers(self):
        import market
        st = dict(cur_round='2/14', slots=6, knowers=[], played={})
        offers = [dict(t='孤独拉格', cx=646, cy=309), dict(t='提升散证等级', cx=646, cy=365)]
        self.assertEqual(market.offers(st, offers), [])

    def test_new_knowers_scoring_and_synergy(self):
        import advise, market
        st_pub = dict(knowers=[dict(id='named', name='公信之冠')], levels={'散证': [20, 3]}, plays=3, disc=3, seen=[])
        self.assertEqual(advise.evaluate(['AS'], st_pub)['可信度'], 23)
        st_bad_levels = dict(knowers=[], levels={'散证': None}, plays=3, disc=3, seen=[])
        self.assertEqual(advise.evaluate(['9M', '9R'], st_bad_levels)['牌型'], '成对')
        st_un = dict(
            knowers=[dict(id='named', name='孤行之冠'), dict(id='named', name='稳定结构')],
            levels={}, plays=3, disc=3, seen=[],
        )
        self.assertEqual(advise.evaluate(['9M', '9R', '4S', '2F'], st_un)['可信度'], 25)
        st_face = dict(
            knowers=[dict(id='named', name='群像'), dict(id='named', name='上流阶层'), dict(id='named', name='加冕')],
            levels={}, plays=3, disc=3, seen=[],
        )
        res = advise.evaluate(['9M'], st_face)
        self.assertEqual(res['传闻'], 10 + 9 + 30)
        self.assertEqual(res['可信度'], 1)
        qunxiang_joy = [dict(t='群像', cx=646, cy=309), dict(t='愉悦：可信度x1.5', cx=750, cy=365)]
        self.assertEqual(market.offers(dict(cur_round='3/14', slots=6, knowers=[], played={}), qunxiang_joy), [])
        with_synergy = dict(cur_round='3/14', slots=6, knowers=[dict(id='named', name='上流阶层')], played={})
        self.assertEqual([r[1] for r in market.offers(with_synergy, qunxiang_joy)], ['群像'])
        even_offer = [dict(t='偶合之冠', cx=646, cy=309), dict(t='普通', cx=750, cy=309)]
        self.assertEqual(market.offers(dict(cur_round='3/14', slots=5, knowers=[], played={}, no_face=False), even_offer), [])
        self.assertEqual([r[1] for r in market.offers(dict(cur_round='3/14', slots=5, knowers=[], played={}, no_face=True), even_offer)], ['偶合之冠'])

    def test_emergency_reroll_guards(self):
        import market
        base = dict(cur_round='3/14', slots=6, knowers=[dict(id='named', name='节俭')])
        self.assertTrue(market.should_reroll(base, 14, 0, count_known=True, refreshed=False))
        self.assertFalse(market.should_reroll(base, 14, 0, count_known=True, refreshed=True))
        self.assertFalse(market.should_reroll(dict(base, slots=1), 14, 0))
        for bad_round in ('2/14', '14/14', '9/4', '3/0'):
            self.assertFalse(market.should_reroll(dict(base, cur_round=bad_round), 14, 0), bad_round)



class TwoPlayTests(unittest.TestCase):
    def test_last_stand_saves_full_house(self):
        from copy import deepcopy
        import advise
        cards='AS AM AR KS KF 8M 6R 3F'.split()
        st=dict(offline_eval=True,knowers=[dict(name='最后一战',id='named')],levels={},disc=0,plays=2,seen=[])
        snapshot=deepcopy(st)
        action,idx,first=strategy.plan(cards,st,1100)
        self.assertEqual(action,'play')
        self.assertTrue(set(idx).isdisjoint({1,2,3,4,5}))
        self.assertEqual(st,snapshot)
        left=[c for i,c in enumerate(cards,1) if i not in idx]
        final=dict(st,last_play=True,plays=1)
        second=advise.solve(left,final,discards=0)[0]
        self.assertGreaterEqual(first['分数']+second['分数'],1100)
        self.assertEqual(second['分数'],2034)

    def test_no_reuse_no_mutation(self):
        import advise
        from copy import deepcopy
        st=dict(knowers=[dict(id='named',name='双射之冠',red=0),
                         dict(id='named',name='饱和集',red=0)],levels={},disc=0,plays=2)
        hand='AS AM KS KM 8F 7F 3S 2R'.split()
        choices=advise.solve(hand,st,discards=0)
        before=deepcopy(st)
        self.assertIsNone(strategy.two_play_finish(choices,st,999999,choices[0]))
        self.assertEqual(st,before)

    def test_win_now_even_with_last_stand(self):
        st=dict(offline_eval=True,knowers=[dict(name='最后一战',id='named')],levels={},disc=0,plays=2)
        cards='AS AM AR KS KF 8M 6R 3F'.split()
        action,idx,first=strategy.plan(cards,st,678)
        self.assertEqual((action,first['分数']),('play',678))


if __name__ == '__main__':
    unittest.main()
