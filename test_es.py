import unittest
from unittest.mock import patch
import es_play
import es_shop
from es_value import ValueShop, TARGETS


def line(text, x, y):
    return dict(t=text, cx=x, cy=y)


class EnhancedTests(unittest.TestCase):
    def test_afu_six_keep_king(self):
        cards = 'KF QR QS JF TR TF 7R 3R'.split()
        st = dict(plays=3, disc=2, money=9, cur_round='6/14',
                  seen='5R 6R 6F 8R 9S'.split(),
                  knowers=[dict(id='named', name=n) for n in ['安可','金月之冠','双子之冠']],
                  levels={'连环':[100,10], '三二互证':[85,9]})
        action, idx, b = es_play.choose(cards, st, 3000)
        self.assertEqual((action, idx, b['分数']), ('play', [2,3,5,6,8], 1000))
        self.assertEqual(b['计分牌'], 'QR QS TR TF'.split())

    def test_locked_instances(self):
        k = dict(name='镜中之冠', paid=5, fated=False)
        self.assertEqual(ValueShop.refund(k), 2)
        for change in [dict(fated=True),dict(fated=None),dict(name='双射之冠'),dict(name='饱和集')]:
            self.assertIsNone(ValueShop.refund(dict(k, **change)))

    def test_last_shop_core_competes_on_immediate_value(self):
        st = dict(knowers=[dict(name='同谋', id='named', paid=5, fated=False)],
                  slots=1, levels={}, max_disc=3, max_plays=3)
        for core in ('双射之冠', '饱和集'):
            for rerolls in (0, 2, 3):
                with self.subTest(core=core, rerolls=rerolls):
                    shop = [dict(name=core, price=5), dict(name='加冕', price=5)]
                    policy = ValueShop(st, 3, 13, TARGETS)
                    for gain, expected in ((-.2, 'leave'), (0, 'leave'), (.1, 'swap')):
                        with patch.object(policy, 'value', side_effect=[.6, .6 + gain]):
                            self.assertEqual(policy.choose(shop[:1], rerolls)[0], expected)
                    with patch.object(policy, 'value', side_effect=[.6, .7, .8]):
                        self.assertEqual(policy.choose(shop, rerolls), ('swap', 1, 0))
                    early = ValueShop(st, 3, 12, TARGETS)
                    with patch.object(early, 'value', side_effect=[.6, .4, .8]):
                        self.assertEqual(early.choose(shop, rerolls), ('swap', 0, 0))

    def test_extra_refresh_only_at_final_shop(self):
        st = dict(knowers=[], slots=1, levels={}, max_disc=3, max_plays=3)
        for rnd, money, rerolls, expected in (
                (12, 100, 2, 'leave'), (12, 30, 1, 'reroll'), (12, 29, 1, 'leave'),
                (13, 6, 2, 'reroll'), (13, 5, 2, 'leave'), (13, 9, 5, 'reroll'),
                (14, 100, 0, 'leave')):
            with self.subTest(rnd=rnd, money=money, rerolls=rerolls):
                policy = ValueShop(st, money, rnd, TARGETS)
                with patch.object(policy, 'value', return_value=0):
                    self.assertEqual(policy.choose([], rerolls)[0], expected)

    def test_core_swap(self):
        st = dict(knowers=[dict(name='镜中之冠', id='named', paid=5, fated=False)],
                  slots=1, levels={}, max_disc=3, max_plays=3)
        shop = [dict(name='双射之冠', price=5)]
        self.assertEqual(ValueShop(st,3,3,TARGETS).choose(shop,0),('swap',0,0))
        st['knowers'][0]['fated'] = True
        self.assertEqual(ValueShop(st,9,3,TARGETS).choose(shop,0)[0],'leave')

    def test_sale_name_and_position(self):
        # the name only counts on the name line under 出售, with its own description agreeing
        pop = [line('出售',511,493),line('加冕',548,536),line('计分时，K与Qx2可信度',533,590),
               line('流淌之冠',640,596)]
        held = ['加冕','流淌之冠']
        with patch.object(es_shop,'reread',return_value=''), patch.object(es_shop.pilot,'log'):
            self.assertIsNone(es_shop.sale_button(pop,495,'流淌之冠',held))
            self.assertIsNone(es_shop.sale_button(pop,440,'加冕',held))
            self.assertIsNone(es_shop.sale_button(pop+[line('宿命',510,600)],495,'加冕',held))
            self.assertEqual(es_shop.sale_button(pop,495,'加冕',held),pop[0])

    def test_wrong_slot_then_correct_popup(self):
        ks = [dict(name=n,id='named',paid=8,fated=False)
              for n in ['苦修','储君之冠','加冕','流淌之冠','安可']]
        st = dict(knowers=ks)
        shop = [line('知情者5/6',340,232),line('桌边服务',300,150),line('下一回合',1203,967)]
        desc = {'加冕':'计分时，K与Qx2可信度','流淌之冠':'打出的传闻包含连环类型+12可信度'}
        def pop(y, n):
            return [line('出售',511,y),line('4',442,y),line(n,548,y+43),line(desc[n],533,y+95)]
        # 5 held: the list pitch is 63 px (measured live), so knower 3 is at 280+3*63=469, knower 2 at 406
        frames = [shop,pop(469,'加冕'),shop,pop(406,'流淌之冠'),[line('知情者4/6',340,232)]]
        with patch.object(es_shop.look,'look',side_effect=[(f,) for f in frames]), patch.object(es_shop,'keep_popup_shot'), \
             patch.object(es_shop.pilot,'settled_balance',return_value=14), \
             patch.object(es_shop.pilot,'save'), patch.object(es_shop.pilot,'log'), \
             patch.object(es_shop.pilot,'click') as click, patch.object(es_shop,'reread',return_value=''):
            self.assertTrue(es_shop.sell_knower(st,3,10,8))
        self.assertEqual([c.args[:2] for c in click.call_args_list],
                         [(340,469),(1700,160),(340,406),(511,406)])
        self.assertEqual([k['name'] for k in ks],['苦修','储君之冠','加冕','安可'])

    def test_unreadable_or_wrong_price_cannot_sell(self):
        shop = [line('知情者1/6',340,232),line('桌边服务',300,150),line('下一回合',1203,967)]
        st = dict(knowers=[dict(name='安可',paid=6,fated=False)])
        for price in (None,2):
            frames = [shop,[line('出售',511,280),line('安可',547,323),line('计分时，人物传闻将额外触发1次',533,375)],shop]
            with patch.object(es_shop.look,'look',side_effect=[(f,) for f in frames]), patch.object(es_shop,'keep_popup_shot'), \
                 patch.object(es_shop,'sell_price_crop',return_value=price), \
                 patch.object(es_shop.pilot,'log'),patch.object(es_shop.pilot,'click') as click:
                self.assertFalse(es_shop.sell_knower(st,0,8,6))
                self.assertEqual([c.args[:2] for c in click.call_args_list],[(340,280),(1700,160)])

    def test_unreadable_price_and_unknown_card(self):
        for k in [dict(name='安可',paid=None),dict(name='未知知情者',paid=5),dict(name='安可',paid=99)]:
            self.assertIsNone(ValueShop.refund(dict(k,fated=False)))

    def test_classic_does_not_enter_es_shop(self):
        with patch.object(es_shop.pilot,'ENHANCED',False), patch.object(es_shop,'shop') as call, \
             patch.object(es_shop.pilot,'check'), patch.object(es_shop.look,'look',return_value=([],)):
            es_shop.pilot.shop(dict(cur_round='3/14'),[])
            call.assert_not_called()
