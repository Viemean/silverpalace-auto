import unittest
import es_play


class BenqinTests(unittest.TestCase):
    def test_live_round_nine(self):
        st = dict(plays=3, disc=3, money=27, cur_round='9/14',
                  seen='AF KM JR 8R 8S'.split(), levels={'三二互证': [85, 9]},
                  knowers=[dict(id='kuxiu', name='苦修', mult=2.5),
                           dict(id='named', name='偶合之冠', blue=50),
                           dict(id='named', name='饱和集', red=4)])
        cards = 'QM TM TF 7M 7F 5S 4F 2R'.split()
        kind, idx, result = es_play.choose(cards, st, 5216)
        self.assertEqual((kind, idx, result['分数']), ('play', [1, 2, 3, 4, 5], 3596))
        self.assertEqual(result['计分牌'], 'TM TF 7M 7F'.split())
        # Historical third hand. A discard forfeits 苦修, even with equal simulated wins.
        st['seen'].extend('TM TF 7M 7F 2R'.split())
        st['plays'] = 2
        cards = 'AS KS QM JM 9M 5S 4F 3S'.split()
        self.assertEqual(es_play.choose(cards, st, 1620)[:2], ('play', [7, 8]))

    def test_unanimous_ties_only(self):
        result = dict(牌型='成对', 计分牌=['TM', 'TF'], 分数=500)
        ref = ('play', [1, 2, 3], result)
        alt = ('play', [1, 2, 4], result)
        n = es_play.N

        def decide(round_id='9/14', wins=n, alt_action=alt, growth=(n, 30, 20),
                   cards='TM TF 2M QM 3S', saved=150):
            return es_play.break_tie(cards.split(), dict(cur_round=round_id),
                {'苦修','双射之冠','饱和集'}, [ref, alt_action], [n, wins],
                [[100, n, 30, 20], [saved, *growth]], ref)

        self.assertIs(decide(), alt)
        self.assertIs(decide('14/14'), ref)
        self.assertIs(decide(wins=n-1), ref)
        self.assertIs(decide(saved=101), ref)
        self.assertIs(decide(cards='TM TF 2M QM QS'), ref)
        for growth in [(n-1,30,20), (n,29,20), (n,30,19)]:
            self.assertIs(decide(growth=growth), ref)
        for move in [('discard', [1,2,4], result), ('play', [1,2], result),
                     ('play', [1,2,4], dict(result, 分数=499)),
                     ('play', [1,2,4], dict(result, 计分牌=['TM','TS']))]:
            self.assertIs(decide(alt_action=move), ref)
