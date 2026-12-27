"""Card-name checks (name_check.py, used by es_shop): cases found in the PR #15 reviews and in replays of live
screenshots. Each must give the real card or nothing, never another card."""
import unittest
import unittest.mock

import name_check as N
import es_shop
from es_value import MODELED

D = N.REF


class ShopName(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(N.shop_name('双子之冠', D['双子之冠'], es_shop.KNOWN)[0], '双子之冠')

    def test_alias(self):
        self.assertEqual(N.shop_name('李生之冠', D['孪生之冠'], es_shop.KNOWN)[0], '孪生之冠')

    def test_legal_misread_is_corrected(self):           # 双射之冠 read as the legal name 双子之冠
        self.assertEqual(N.shop_name('双子之冠', D['双射之冠'], es_shop.KNOWN)[0], '双射之冠')

    def test_one_wrong_char(self):
        self.assertEqual(N.shop_name('墨契之冠', D['默契之冠'], es_shop.KNOWN)[0], '默契之冠')

    def test_edition_text_and_width(self):              # half-width colon edition text, full-width brackets
        self.assertEqual(N.shop_name('流淌之冠', D['流淌之冠'] + '狡猾:可信度+10', es_shop.KNOWN)[0], '流淌之冠')
        self.assertEqual(N.shop_name('偶合之冠', '偶数传闻（10、8、6、4、2）计分时+4可信度', es_shop.KNOWN)[0], '偶合之冠')

    def test_missing_reference_is_not_replaced(self):   # 流淌之冠 without its reference must not become 众者之冠
        saved = D.pop('流淌之冠')
        try:
            for t in ('流淌之冠', '众者之冠', '流淌之冖'):
                self.assertNotEqual(N.shop_name(t, '打出的传闻包含连环类型+12可信度', es_shop.KNOWN)[0], '众者之冠')
        finally:
            D['流淌之冠'] = saved

    def test_no_name_line(self):
        self.assertIsNone(N.shop_name('', D['双子之冠'], es_shop.KNOWN)[0])

    def test_every_modeled_card_swapped_to_a_similar_name(self):
        for real in MODELED:
            for other in N.similar(real, MODELED):
                if other != real:
                    got = N.shop_name(other, D[real], es_shop.KNOWN)[0]
                    self.assertIn(got, (real, None), f'{real} read as {other} -> {got}')


class HeldName(unittest.TestCase):
    held = ['双射之冠', '双子之冠', '饱和集']

    def test_right(self):
        self.assertEqual(N.held_name('双射之冠', D['双射之冠'], self.held)[0], '双射之冠')

    def test_legal_misread_refused(self):
        self.assertIsNone(N.held_name('双子之冠', D['双射之冠'], self.held)[0])

    def test_no_name_line_half_description(self):
        self.assertIsNone(N.held_name('', '打出的传闻包含成对类型+8可信度', self.held)[0])

    def test_two_char_names_must_be_exact(self):
        self.assertIsNone(N.held_name('苦俢', D['苦修'], ['苦修', '特权'])[0])

    def test_one_wrong_char(self):
        self.assertEqual(N.held_name('李生之冠', D['孪生之冠'], ['孪生之冠', '饱和集'])[0], '孪生之冠')
        self.assertEqual(N.held_name('霜雪之寇', D['霜雪之冠'], ['霜雪之冠', '血蔷之冠'])[0], '霜雪之冠')

    def test_no_reference_blocks_sale_even_for_exact_title(self):
        with unittest.mock.patch.dict(D):
            D.pop('双子之冠')
            for desc in ('', D['双射之冠']):
                self.assertIsNone(N.held_name('双子之冠', desc, self.held)[0])

    def test_swapped_to_another_held_name(self):
        held = sorted(MODELED)
        self.assertLessEqual(MODELED - D.keys(), {'好事之徒'})
        for real in MODELED & D.keys():
            for other in held:
                if other != real:
                    self.assertNotEqual(N.held_name(other, D[real], held)[0], other, f'{real} shown as {other}')


class SaleButton(unittest.TestCase):
    """es_shop.sale_button: name only from the name line under 出售; a neighbouring name does not count."""
    def setUp(self):
        self.reread = es_shop.reread
        es_shop.reread = lambda region, cy: ''          # tier 3 has nothing better to read in these cases
        es_shop.pilot.log = lambda *a: None

    def tearDown(self):
        es_shop.reread = self.reread

    def pop(self, title, desc, extra=()):
        p = [dict(t='出售', cx=511, cy=330), dict(t='普通', cx=547, cy=396), dict(t=desc, cx=533, cy=424)]
        if title:
            p.append(dict(t=title, cx=548, cy=373))
        return p + list(extra)

    def test_right(self):
        self.assertIsNotNone(es_shop.sale_button(self.pop('双射之冠', D['双射之冠']), 330, '双射之冠', HeldName.held))

    def test_neighbour_name_without_name_line(self):
        p = self.pop('', '打出的传闻包含成对类型+8可信度', [dict(t='双子之冠', cx=600, cy=300)])
        self.assertIsNone(es_shop.sale_button(p, 330, '双子之冠', HeldName.held))

    def test_fated(self):
        self.assertIsNone(es_shop.sale_button(self.pop('双射之冠', D['双射之冠'] + '宿命：无法卖出或摧毁'), 330,
                                              '双射之冠', HeldName.held))


class ShopReread(unittest.TestCase):
    """A shop name line read only in part ('双' or '双射' of 双射之冠) goes to the enlarged re-read."""
    def run_slot(self, title, reread_text):
        calls = []
        saved = es_shop.reread, es_shop.auto.price, es_shop.pilot.displayed_price
        es_shop.reread = lambda region, cy: calls.append(region) or reread_text
        es_shop.auto.price = lambda xy: 6
        es_shop.pilot.displayed_price = lambda ls, x, y: 6
        try:
            x, y = es_shop.SLOTS[0]
            ls = [dict(t=title, cx=x - 211, cy=y - 167), dict(t=D['双射之冠'], cx=x - 120, cy=y - 100)]
            return es_shop.parse_slot(ls, x, y), calls
        finally:
            es_shop.reread, es_shop.auto.price, es_shop.pilot.displayed_price = saved

    def test_one_char(self):
        p, calls = self.run_slot('双', '双射之冠')
        self.assertTrue(calls); self.assertEqual(p['name'], '双射之冠')

    def test_two_chars(self):
        p, calls = self.run_slot('双射', '双射之冠')
        self.assertTrue(calls); self.assertEqual(p['name'], '双射之冠')

    def test_reread_fails(self):
        p, calls = self.run_slot('双', '')
        self.assertTrue(calls); self.assertIsNone(p)

    def test_clean_name_no_reread(self):
        p, calls = self.run_slot('双射之冠', '')
        self.assertFalse(calls); self.assertEqual(p['name'], '双射之冠')


class Pitch(unittest.TestCase):
    def test_pitch(self):
        self.assertEqual([es_shop.pitch(n) for n in (1, 5, 6, 7)], [63, 63, 55, 55])


if __name__ == '__main__':
    unittest.main()
