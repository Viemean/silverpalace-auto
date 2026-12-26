"""Route choice and draw evaluation. No GUI or persistent writes."""
import advise,random
from itertools import combinations
from math import comb
from collections import Counter
from functools import lru_cache
PAIR={'成对','双发','三方','三二互证','四家族'}
def names(st): return {k['name'] for k in st['knowers']}
def two_play_finish(choices, st, need, preferred):
    """Find a finish with cards already in hand. Ignore all future draws."""
    boosters = [k for k in st['knowers'] if k['name'] in ('双射之冠','饱和集')]
    cache = {}
    def followups(first):
        bonus = tuple(8 if k['name']=='双射之冠' and first['牌型'] in PAIR else
                      4 if k['name']=='饱和集' and len(first['计分牌'])==5 else 0
                      for k in boosters)
        if bonus not in cache:
            if not any(bonus) and '最后一战' not in names(st):
                cache[bonus] = [(x['分数'],set(x['位置'])) for x in choices]
            else:
                ks = [dict(k) for k in st['knowers']]
                active = [k for k in ks if k['name'] in ('双射之冠','饱和集')]
                for k, gain in zip(active,bonus):
                    k['red'] = k.get('red',0) + gain
                final = dict(st,knowers=ks,plays=1,last_play=True)
                scores = [(advise.evaluate(x['出牌'],final,discards=st['disc'])['分数'],
                           set(x['位置'])) for x in choices]
                cache[bonus] = sorted(scores,key=lambda pair:-pair[0])
        return cache[bonus]

    for first in [preferred, *choices]:
        for score, positions in followups(first):
            if first['分数'] + score < need:
                break
            if positions.isdisjoint(first['位置']):
                return first
    return None

def flush_plan(cards, st, need, best):
    # A sure finish already earns the maximum remaining-play reward.
    if best['分数'] >= need:
        return 'play', best['位置'], best
    if not st['disc'] or any(c[1] not in 'MF' for c in cards):
        return None
    if '苦修' in names(st) and st['disc'] == 3 and st['plays'] > 1:
        return None  # Keep the growth trigger unless the normal plan needs a discard.

    pool = unseen(cards, st)
    options = []
    def hands(points):
        return min(st['plays'] + 1, (need + points - 1) // points) if points else st['plays'] + 1

    baseline = hands(best['分数'])
    made = best['牌型'] in ('同族', '族中秘闻')
    for suit in 'MF':
        if made:
            if best['出牌'][0][1] != suit:
                continue
            keep = best['出牌']
            drop = [i for i in range(1, len(cards)+1) if i not in best['位置']]
        else:
            keep = [c for c in cards if c[1] == suit]
            drop = [i for i, c in enumerate(cards, 1) if c[1] != suit]
            if len(keep) != 4:
                continue
        n = len(drop)
        if not 1 <= n <= min(5, len(pool)):
            continue

        def value(group):
            hand = sorted(group, key=lambda c: advise.RANKS.index(c[0]), reverse=True)
            return advise.evaluate(hand, st, discards=st['disc'] - 1)['分数']

        floor = value(keep) if made else 0
        scores = []
        for card in pool:
            if card[1] == suit:
                scores.append(max(value(group) for group in combinations(keep + [card], 5)))
        total = comb(len(pool), n)
        miss = comb(len(pool) - len(scores), n)
        points = floor * miss
        turns = hands(floor) * miss
        for i, score in enumerate(sorted(scores, reverse=True)):
            count = comb(len(pool)-i-1, n-1)
            points += count * score
            turns += count * hands(score)
        saved = baseline - turns / total
        expected = points / total
        if saved > 0 and expected >= best['分数'] or (
                not made and st['plays'] > 1 and expected > best['分数'] and saved >= 0):
            options.append((saved, expected, drop))
    if options:
        return 'discard', max(options)[2], best
    return None


def plan(cards,st,need):
    disc=st['disc'];plays=st['plays'];owned=names(st)
    choices=advise.solve(cards,st,discards=disc)
    best=choices[0];goal=need/max(plays,1)
    if st.get('moon_feather') and st.get('prefer_flush', False):
        move = flush_plan(cards, st, need, best)
        if move:
            return move
    if '双射之冠' in owned:
        pair=next((b for b in choices if b['牌型'] in PAIR),None)
        if pair and (pair['分数'] >= need or
                     (plays > 1 and best['分数'] < need and pair['分数'] >= best['分数']*.86)):
            best=pair
    direct=('play',best['位置'],best)
    score=best['分数']
    if score>=need:return direct
    # Never waste the scoring hands required to reach the target.
    if disc and (plays==1 or score<goal*.85 or (disc>=3 and score<goal and score<1000)):
        if plays>1 and best['牌型'] in {'三二互证','四家族','族中秘闻'}:return direct
        if disc==2 and '穷途之冠' in owned and plays>1 and score>=goal*.55:return direct
        drop=draw(cards,st,need if plays==1 else goal,score)
        if drop:return ('discard',drop,best)
    if plays>1:
        # Same score and same scoring cards only. Never convert a strong pair into a weaker hand.
        def potential(b):
            left=[c for i,c in enumerate(cards,1) if i not in b['位置']]
            pairs=sum(n*(n-1)//2 for n in Counter(c[0] for c in left).values())
            high=sum(c[0] in 'KQ' for c in left) if '加冕' in owned else 0
            return 4*pairs+3*high+len(b['位置'])
        best=max((b for b in choices if b['分数']==score and b['牌型']==best['牌型'] and b['计分牌']==best['计分牌']),key=potential)
    if (st.get('enhanced') or st.get('offline_eval')) and plays==2 and disc==0:
        # Keep the normal tie-breaker if it already leaves a winning follow-up.
        best=two_play_finish(choices,st,need,best) or best
    return 'play',best['位置'],best

def unseen(cards, st):
    # 库拉蒂 has two copies of each rank in both remaining suits.
    suits = 'MMFF' if st.get('moon_feather') else 'MRSF'
    remaining=[r+s for r in advise.RANKS for s in suits if not (st.get('no_face') and r in 'JQK')]  # 03: deck has no J/Q/K
    for c in list(cards)+st.get('seen',[]):
        if c in remaining:remaining.remove(c)
    return remaining

def draw(cards,st,goal,score):
    remaining = unseen(cards, st)
    if len(remaining)<5:return []
    owned=names(st);counts=Counter(c[0] for c in cards)
    candidates=set()
    def keep(yes):
        drop=tuple(sorted((i for i,c in enumerate(cards) if not yes(i,c)),key=lambda i:advise.val(cards[i]))[:5])
        if drop:candidates.add(drop)
    keep(lambda i,c:counts[c[0]]>=2 or ('加冕' in owned and c[0] in 'KQ'))
    keep(lambda i,c:False)
    for suit in (['MR','SF'] if '同盟' in owned else 'MRSF'):
        if sum(c[1] in suit for c in cards)>=3:keep(lambda i,c:c[1] in suit)
    for runs in ('A2345', *(advise.RANKS[r:r+5] for r in range(9))):  # 含 A-2-3-4-5 低点小顺子
        if len(set(c[0] for c in cards)&set(runs))>=4:
            keep(lambda i,c:c[0] in runs and c[0] not in [p[0] for p in cards[:i]])
    # Preserve a made scoring core while replacing only the kickers.
    # Especially important for 3 of a kind with another pair already in hand.
    if st['plays']==1 and st['disc']==1:
        for rank, count in counts.items():
            if count==3:
                keep(lambda i,c:c[0]==rank)
    rng=random.Random(''.join(cards)+str(st['disc']))
    samples=[rng.sample(remaining,5) for _ in range(16)]
    # Scope the cache to a decision: the score depends on the exact state
    # and left-to-right order. No approximation of the scores below the cap.
    @lru_cache(maxsize=32768)
    def value(combo):
        return advise.evaluate(combo, st, discards=st['disc']-1)['分数']
    def capped(hand):
        maximum=0
        for size in range(min(5,len(hand)),0,-1):
            for combo in combinations(hand,size):
                maximum=max(maximum,value(combo))
                if maximum>=goal:return goal
        return maximum
    top=(-1,-1);result=[]
    for drop in sorted(candidates):
        left=[c for i,c in enumerate(cards) if i not in drop]
        vals=[capped(left+s[:len(drop)]) for s in samples]
        metric=(sum(v>=goal for v in vals),sum(min(goal,v) for v in vals)/len(vals))
        if metric>top:
            top=metric;result=[i+1 for i in drop]
    return result if st['plays']==1 or top[1]>score*1.06 else []

