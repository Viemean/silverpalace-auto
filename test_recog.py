"""Card layout regression tests using the existing rank templates."""
import os
import unittest
from unittest.mock import Mock, patch
from target_guard import confirmed_target

import cv2
import numpy as np
import recog


class HandLayoutTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(recog.LAST_N.__setitem__, 0, recog.LAST_N[0])
        recog.LAST_N[0] = None

    def make_frame(self, n, raised=()):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        templates = recog.templates()
        ranks = 'KQJT9865432A'[:n]
        pitch = min(110, 792 / (n - 1))
        for i, rank in enumerate(ranks):
            x, y = 518 + round(i * pitch), 809 - (60 if i in raised else 0)
            frame[y:y+170, x:x+110] = 245
            glyph = templates[rank][0]
            frame[y+6:y+46, x+6:x+42][glyph > 127] = 0
            frame[y+60:y+95, x+35:x+65] = (180, 20, 20)
        return frame, ranks

    def check_layout(self, n, raised=()):
        frame, ranks = self.make_frame(n, raised)
        cards = recog.read_hand(frame)
        self.assertEqual([c['card'] for c in cards], [r+'R' for r in ranks])
        self.assertEqual([i for i,c in enumerate(cards) if c['selected']], list(raised))

    def test_bright_background_above_nine(self):
        for n in (8, 9, 10):
            frame, ranks = self.make_frame(n)
            x, y = recog.cards(frame)[4]
            frame[y-60:y-40, x+52:x+83] = 245
            self.assertEqual(recog.cards(frame)[4][1], y-60)
            recog.LAST_N[0] = 9 if n == 8 else None
            cards = recog.read_hand(frame)
            self.assertEqual([c['card'] for c in cards], [r+'R' for r in ranks])
            self.assertFalse(any(c['selected'] for c in cards))

    def test_real_selection_next_to_false_top(self):
        frame, ranks = self.make_frame(8, (3,))
        x, y = recog.cards(frame)[2]
        frame[y-60:y-40, x+52:x+83] = 245
        cards = recog.read_hand(frame)
        self.assertEqual([i for i,c in enumerate(cards) if c['selected']], [3])
        self.assertEqual(cards[2]['card'], ranks[2]+'R')

    def test_uncertain_lower_suit_does_not_clear_selection(self):
        frame, _ = self.make_frame(8)
        x, y = recog.cards(frame)[2]
        frame[y-60:y-40, x+52:x+83] = 245
        frame[y+60:y+95, x+35:x+65] = 245
        self.assertTrue(recog.read_hand(frame)[2]['selected'])

    def test_normal_and_overlapping_cards(self):
        for n in (8, 9, 10, 9, 8):
            with self.subTest(n=n):
                self.check_layout(n)
                self.check_layout(n, (0, 3, n-1))

    def test_ten_cards_on_resume(self):
        self.check_layout(10, (1, 2, 5, 7, 9))

    def test_extra_hand_slots_and_return_to_normal(self):
        for n in (11, 12, 10, 9, 8):
            with self.subTest(n=n):
                self.check_layout(n)
                self.check_layout(n, (0, 2, 4, 6, n-1))


    def sleeve_case(self):
        before = recog.read_hand(self.make_frame(8)[0])
        frame, _ = self.make_frame(8, (3, 4, 5))
        x, y = recog.cards(frame)[2]
        frame[y-60:y-40, x+52:x+83] = 245
        after = recog.read_hand(frame)
        self.assertEqual([i+1 for i,c in enumerate(after) if c['selected']], [3,4,5,6])
        return before, frame, after

    def test_sleeve_and_three_selected_no_correction_click(self):
        import game
        before, frame, after = self.sleeve_case()
        with patch.object(game, 'hand', return_value=(frame,after)), patch.object(game, 'act') as act, patch('time.sleep'):
            game.select([4,5,6], before=before)
            act.assert_not_called()

    def test_genuine_missed_card_still_gets_clicked(self):
        import game
        before, frame, after = self.sleeve_case()
        final = self.make_frame(8, (2, 3, 4, 5))[0]
        done = (final, recog.read_hand(final))
        scans = [(frame,after)] * 2 + [done] * 2
        with patch.object(game, 'hand', side_effect=scans), patch.object(game, 'act') as act, patch('time.sleep'):
            game.select([3,4,5,6], before=before)
            act.assert_called_once_with('click', before[2]['x'], before[2]['y'])

    def test_unreadable_rank_blocks_clicks(self):
        import game
        before, frame, after = self.sleeve_case()
        x, y = before[2]['x'] - recog.CW//2, before[2]['y'] - 90
        frame[y+6:y+46,x+6:x+42] = 245
        with patch.object(game, 'hand', return_value=(frame,after)), patch.object(game, 'act') as act, patch('time.sleep'):
            with self.assertRaisesRegex(SystemExit, '无法确认'):
                game.select([4,5,6], before=before)
            act.assert_not_called()

    def test_enlarged_last_card_moves_left_while_tray_expands_right(self):
        for n in (8, 9, 10):
            for raised in [(n-1,), (0, 1, 3, n-2, n-1), (1, 2, 3, 4, n-1),
                           (0, 1, 2, n-2, n-1), (0, 2, 4, n-2, n-1)]:
                with self.subTest(n=n, raised=raised):
                    original, _ = self.make_frame(n)
                    before = recog.read_hand(original)
                    frame = original.copy()
                    for i in range(n):
                        x, y = before[i]['x'] - recog.CW//2, before[i]['y'] - 90
                        card = original[y:y+170, x:x+110].copy()
                        if i not in raised:
                            frame[y:y+170, x:x+110] = card
                            continue
                        card[:, 83:] = 245
                        frame[y-67:y+128, x-8:x+118] = cv2.resize(card, (126,195))
                    current = recog.read_hand(frame)
                    self.assertEqual(recog.checked_selection(frame, current, before),
                                     {i+1 for i in raised})

    def test_action_button_above_seventh_card(self):
        before = recog.read_hand(self.make_frame(10)[0])
        frame, _ = self.make_frame(10, (4, 5, 6, 8, 9))
        x = before[6]['x']
        frame[742:912,x-55:x+33] = frame[749:919,x-55:x+33].copy()
        frame[683:717,x-12:x+24] = 245
        current = recog.read_hand(frame)
        self.assertLess(current[6]['y'], before[6]['y']-90)
        self.assertEqual(recog.checked_selection(frame, current, before), {5,6,7,9,10})
        frame[742:790,x-55:x-12] = 245
        # 10 cards are a tight hand: an unreadable raised corner may be settled by the lower edges together
        # with the reader's raised flags, but never into a wrong selection
        self.assertIn(recog.checked_selection(frame, recog.read_hand(frame), before), (None, {5,6,7,9,10}))

    def test_selection_verification_across_layouts(self):
        for n in (8, 9, 10, 11, 12):
            before = recog.read_hand(self.make_frame(n)[0])
            for raised in [(), (2,), (0,1,2,3,4), (0,2,n-1)]:
                with self.subTest(n=n, raised=raised):
                    frame, _ = self.make_frame(n, raised)
                    after = recog.read_hand(frame)
                    self.assertEqual(recog.checked_selection(frame, after, before), {i+1 for i in raised})
                    # a hand the reader miscounts falls back to each card's lower edge: the truth or nothing
                    self.assertIn(recog.checked_selection(frame, after[:-1], before), (None, {i+1 for i in raised}))

    def test_stationary_corner_needs_edge_and_suit(self):
        before = recog.read_hand(self.make_frame(10)[0])
        frame, _ = self.make_frame(10, (0, 2))
        x, y = before[1]['x'], before[1]['y'] - 90
        frame[y+6:y+46, x-49:x-13] = 245
        after = recog.read_hand(frame)
        self.assertEqual(recog.checked_selection(frame, after, before), {1, 3})
        after[1]['card'] = 'KM'
        self.assertIn(recog.checked_selection(frame, after, before), (None, {1, 3}))      # tight hand: see above
        frame[y-48:y, x-10:x+18] = 245
        self.assertIn(recog.checked_selection(frame, recog.read_hand(frame), before), (None, {1, 3}))

    def test_selection_check_default_and_opt_out(self):
        import pilot
        before = recog.read_hand(self.make_frame(8)[0])
        with patch.object(pilot.game, 'select') as select, patch.object(pilot, 'click') as click, patch('time.sleep'):
            pilot.pick_cards([2, 4], before)
            select.assert_called_once_with([2, 4], before=before)
            click.assert_not_called()
            with patch.object(pilot, 'VERIFY_SELECTION', False):
                pilot.pick_cards([4, 2], before)
            self.assertEqual(select.call_count, 1)
            self.assertEqual([c.args[:2] for c in click.call_args_list],
                             [(before[i]['x'], before[i]['y']) for i in (1, 3)])

    def test_conflicting_suit_or_two_matching_heights_rejected(self):
        before, frame, after = self.sleeve_case()
        x, y = before[2]['x'] - recog.CW//2, before[2]['y'] - 90
        frame[y-60:y, x:x+45] = frame[y:y+60, x:x+45]
        # Both corners can be visible during transitions. Neither can prove a selection.
        self.assertIsNone(recog.checked_selection(frame, recog.read_hand(frame), before))
        before, frame, after = self.sleeve_case()
        frame[y+60:y+95,x+35:x+65] = (20, 40, 200)
        self.assertIsNone(recog.checked_selection(frame, after, before))


class RecognitionChecks(unittest.TestCase):
    def test_hand_counter_and_confidence(self):
        import pilot
        lines = [dict(t='5/12',cx=1600,cy=80),dict(t='10／10',cx=967,cy=1007)]
        self.assertEqual(pilot.hand_size(lines),10)
        self.assertIsNone(pilot.hand_size(lines[:1]))
        cards = [dict(rank_conf=.9,suit_conf=.95) for _ in range(10)]
        self.assertTrue(pilot.confident(cards,10))
        self.assertFalse(pilot.confident(cards[:9],10))
        self.assertFalse(pilot.confident([],None))
        cards[-1]['rank_conf']=.79
        self.assertFalse(pilot.confident(cards,10))

    def test_shop_price_positions(self):
        import pilot
        lines = [dict(t='7',cx=835,cy=477),dict(t='5',cx=1375,cy=475)]
        self.assertEqual(pilot.displayed_price(lines,1397,476),5)
        self.assertEqual(pilot.displayed_price(lines,857,476),7)
        self.assertIsNone(pilot.displayed_price(lines,857,698))
        self.assertIsNone(pilot.displayed_price(lines*2,857,476))
    def test_merged_price_button(self):
        import pilot
        for label in ('5|购买','值5|购买','5丨购买'):
            self.assertEqual(pilot.displayed_price([dict(t=label,cx=1400,cy=476)],1397,476),5)
        for label in ('购买','31购买','15元','5|更换'):
            self.assertIsNone(pilot.displayed_price([dict(t=label,cx=1400,cy=476)],1397,476))


class TargetTests(unittest.TestCase):
    def test_normal_target(self):
        read = Mock(return_value=1100)
        self.assertEqual(confirmed_target(1100,read,300,'1100'),1100)
        self.assertEqual(read.call_count,1)

    def test_low_and_high(self):
        for wrong in (110,71100,None):
            read = Mock(side_effect=[wrong,1100,wrong,1100])
            self.assertEqual(confirmed_target(wrong,read,300),1100)
            self.assertEqual(read.call_count,4)

    def test_persistent_spike(self):
        self.assertIsNone(confirmed_target(71100,lambda:71100,300,'1100'))

    def test_no_majority(self):
        read = Mock(side_effect=[1500,1500,1100,None])
        self.assertIsNone(confirmed_target(1100,read,300))

    def test_real_decline_is_allowed(self):
        read = Mock(return_value=900)
        self.assertEqual(confirmed_target(900,read,1100),900)
        self.assertEqual(read.call_count,4)


class GuardTests(unittest.TestCase):
    def test_bad_actions_are_rejected(self):
        import pilot
        for action,idx,discards in [('discard',[1],0),('play',[1,1],2),('play',[0],2),
                                    ('play',[11],2),('play',[],2),('play',[1,2,3,4,5,6],1),
                                    ('other',[1],3)]:
            with self.subTest(action=action,idx=idx),self.assertRaises(SystemExit):
                pilot.check_action(action,idx,10,discards)
        pilot.check_action('play',[1,3,5,8,10],10,0)
        pilot.check_action('discard',[10],10,1)

class PurchaseTests(unittest.TestCase):
    def test_upgrade_animation(self):
        import pilot
        from unittest.mock import patch
        with patch.object(pilot.game, 'money', side_effect=[None, None, None, 26]) as read, \
             patch.object(pilot.time, 'sleep'), patch.object(pilot, 'check'):
            self.assertEqual(pilot.settled_balance(26),26)
            self.assertEqual(read.call_count,4)

    def test_never_infer_payment_from_a_missing_shop(self):
        import pilot
        from unittest.mock import patch
        with patch.object(pilot.game, 'money', return_value=None) as read, \
             patch.object(pilot.time, 'sleep'), patch.object(pilot, 'check'):
            self.assertIsNone(pilot.settled_balance(26))
            self.assertEqual(read.call_count,6)


class BigHandSelection(unittest.TestCase):
    """11-card hand (尔阁): five raised cards overlap and the hand reader miscounts them; the lower-edge check
    still tells which confirmed cards are raised. Frames from a live run (UID corner blacked out)."""
    before = [dict(card=c, x=x, y=899, selected=False) for c, x in
              [('KM', 569), ('JR', 649), ('JF', 729), ('TR', 809), ('TS', 889), ('9M', 969), ('9R', 1050),
               ('7M', 1130), ('7F', 1210), ('4M', 1290), ('3F', 1370)]]

    def check(self, name):
        a = recog.load(os.path.join(os.path.dirname(__file__), 'tests_data', name))
        import copy
        return recog.checked_selection(a, recog.read_hand(a), copy.deepcopy(self.before))

    def test_raised(self):
        self.assertEqual(self.check('hand11_raised.png'), {7, 8, 9, 10, 11})

    def test_none_raised(self):
        self.assertEqual(self.check('hand11_before.png'), set())
