import unittest
from copy import deepcopy
import advise
import market
import simulate
from evaluate_extra import pick


class ExtraTests(unittest.TestCase):
    def setUp(self):
        self.st = dict(offline_eval=True,knowers=[], levels={}, slots=6, cur_round='3/14')
        self.shop = [dict(name='同乐之冠',price=4,desc='宿命'),None,None,None]

    def test_scoring(self):
        for cards, name, gain in [('AM KM 9M 7M 2M','同乐之冠',10),
                                  ('AM AS 9M 9F 2M','镜中之冠',10),
                                  ('AM AS 9M 9F 9S','镜中之冠',10),
                                  ('AM AS','镜中之冠',0),
                                  ('AM AS','同乐之冠',0)]:
            play = cards.split()
            before = advise.evaluate(play,self.st)
            after = advise.evaluate(play,dict(self.st,knowers=[dict(id='named',name=name)]))
            self.assertEqual(after['可信度']-before['可信度'],gain)

    def test_experimental_only(self):
        ls=simulate.screen(self.shop)
        # 同乐之冠已纳入正式白名单
        self.assertTrue(market.offers(self.st,ls))
        before=deepcopy(self.st)
        self.assertIsNone(pick(self.st,self.shop,3,3,'wide'))
        self.assertIsNone(pick(self.st,self.shop,8,2,'third'))
        self.assertIsNone(pick(self.st,self.shop,8,4,'wide'))
        _,rec=pick(self.st,self.shop,8,3,'third')
        self.assertFalse(rec.get('temporary'))
        self.assertEqual(rec['name'],'同乐之冠')
        self.assertEqual(self.st,before)
        self.assertTrue(market.offers(self.st,ls))
        self.st['knowers']=[rec]
        self.assertIsNone(pick(self.st,self.shop,8,3,'third'))
        self.shop[0]['name']='镜中之冠'
        self.assertIsNone(pick(self.st,self.shop,8,3,'rescue'))
        self.assertIsNotNone(pick(self.st,self.shop,8,3,'third'))

    def test_income_card(self):
        self.shop[0].update(name='白银生长',price=6)
        self.assertIsNone(pick(self.st,self.shop,8,3,'wide'))
        self.assertIsNotNone(pick(self.st,self.shop,8,2,'wide'))

class ComparisonTests(unittest.TestCase):
    def test_paired_outcomes(self):
        from compare_trials import compare
        a = {(3,1):0, (3,2):4, (3,3):7}
        b = {(3,3):4, (3,2):0, (3,1):5}
        _, counts, losses = next(compare(a,b))
        self.assertEqual(losses,[1])
        self.assertEqual(counts['rescued'],1)
        self.assertEqual(counts['earlier_loss'],1)
        del b[3,1]
        with self.assertRaises(ValueError):
            list(compare(a,b))
