"""Best play for current hand with the knowers held (state.json). Extends score.py.
Knower effect ids (top-to-bottom order in state['knowers']):
  even4   偶合之冠: each scored even card (10,8,6,4,2) +4 可信度 (per-card, applied first)
  moon    金月之冠: each scored 月牙 +3 可信度 (per-card), then +10 可信度
  pair    默契之冠: 双发 +60 传闻, 可信度 x1.5
  kuxiu   苦修: 传闻 +blue (恐惧版 +50), 可信度 x mult
Seal 'joy' (取悦) on a card: that card scoring -> 可信度 x1.5 (applied per-card, after additions)."""
import json, os, sys
from itertools import combinations
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from score import parse, classify, BASE, RANKS
STATE = os.path.join(HERE, 'state.json')

DEFAULT_STATE = dict(levels={}, knowers=[], seals=[], last_discards=3, max_disc=3, max_plays=3, slots=6, targets={})


def load_state():
    st = {}
    if os.path.exists(STATE):
        with open(STATE, encoding='utf-8-sig') as f:
            st = json.load(f)
    for k, v in DEFAULT_STATE.items():  # a first run that starts mid-match has no state.json yet
        st.setdefault(k, json.loads(json.dumps(v)))
    return st

def val(c): return 11 if c[0] == 'A' else min(10, RANKS.index(c[0]) + 2)

suit_bonus={'金月之冠':'M','霜雪之冠':'S','血蔷之冠':'R','长风之冠':'F'}
LAGER_STEP={'散证':10,'成对':15,'双发':20,'三方':20,'连环':30,'同族':15,'三二互证':25,'四家族':40,'族中秘闻':40}

def evaluate(cards, st, joy=(), discards=4):
    offline = st.get('enhanced') or st.get('offline_eval', False)
    ks = [k['id'] for k in st['knowers']]
    if 'alliance' in ks:  # 同盟: 月牙=蔷薇, 雪花=羽毛 for suit checks
        name = classify([c[0] + {'R': 'M', 'F': 'S'}.get(c[1], c[1]) for c in cards])
    else:
        name = classify(cards)
    names = [k.get('name') for k in st['knowers']]
    if '跳跃' in names and name in ('三方', '双发', '成对', '散证', '同族') and len(cards) == 5:
        # 跳跃允许相邻间隔 1 点，且按 A=14 与 A=1（低点）分别判定
        v = sorted(RANKS.index(c[0]) for c in cards)
        v_low = sorted(-1 if c[0] == 'A' else RANKS.index(c[0]) for c in cards)
        if len(set(v)) == 5 and any(all(1 <= b - a <= 2 for a, b in zip(seq, seq[1:])) for seq in (v, v_low)):
            name = '族中秘闻' if name == '同族' else '连环'
    blue, red = st['levels'].get(name, BASE[name])
    cnt = Counter(c[0] for c in cards)
    if 'radiate' in ks: used = list(cards)  # 辐射: every played card scores
    elif name == '散证': used = [max(cards, key=lambda c: RANKS.index(c[0]))]
    elif name in ('四家族', '三方', '双发', '成对'): used = [c for c in cards if cnt[c[0]] > 1]
    else: used = list(cards)
    pair=name in ('成对','双发','三方','三二互证','四家族')
    two_pair=name in ('双发','三二互证')
    three=name in ('三方','三二互证','四家族')
    flush=name in ('同族','族中秘闻')
    straight=name in ('连环','族中秘闻')
    all_face='群像' in names
    for c in used:
        face=all_face or c[0] in 'JQK'
        even=c[0] in 'T8642'
        odd=c[0] in 'A9753'
        triggers=1+int('奇数至上' in names and odd)+int('偶数至上' in names and even)+int('安可' in names and face)
        for _ in range(triggers):
            blue+=val(c)
            # 单牌额外效果（愉悦 x1.5）先于单牌类知情者结算
            if c in joy:red*=1.5
            # Per-card modifiers resolve in slot order. An earlier multiplier
            # must not double a later flat bonus.
            for effect in names:
                if effect=='偶合之冠' and even:red+=4
                elif effect=='奇巧之冠' and odd:blue+=31
                elif effect=='首秀' and face:red+=6
                elif effect=='上流阶层' and face:blue+=30
                elif effect=='加冕' and c[0] in 'KQ':red*=2
                elif effect in suit_bonus and suit_bonus[effect]==c[1]:red+=3
    un_used=len(cards)-len(used)
    for k in st['knowers']:
        n=k.get('name','')
        if n=='穷途之冠' and discards>=2:red+=15
        # 实测储君之冠在知情者栏位阶段按计分牌数量结算，不早于左侧乘算知情者
        if n=='储君之冠':blue+=3*len(used);red+=2*len(used)
        if n=='节俭':blue+=25*discards
        if n=='同谋':red+=3*len(names)
        if n=='公信之冠':
            total_levels=9+sum((v[0]-BASE[h][0])//LAGER_STEP[h] for h,v in st.get('levels',{}).items() if h in LAGER_STEP and isinstance(v,(list,tuple)) and v)
            red+=2*total_levels
        # 孤行之冠与稳定结构均为当次先成长再计分，累计增量记录在 k['red'] 中
        if n=='孤行之冠':red+=5+4*un_used
        if n=='稳定结构' and un_used==2:red+=10
        if n=='双子之冠' and pair:red+=8
        if n=='双射之冠' and pair:red+=8
        # 同盟同族也可能含对子，孪生之冠只加一次。
        if n=='孪生之冠' and (pair or ((offline or st.get('moon_feather')) and flush and len(cnt)<len(used))):blue+=50
        if n=='默契之冠' and two_pair:blue+=60
        if n=='镜中之冠' and two_pair:red+=10
        if n=='众者之冠' and three:red+=12
        if n=='二进之冠' and len(used)==2:red+=15
        if n=='同乐之冠' and flush:red+=10
        if n=='血亲之冠' and flush:blue+=60
        if n=='亲与爱' and flush:red*=2
        if n=='顺与从' and straight:red*=3
        if n=='流淌之冠' and straight:red+=12
        if n=='承继之冠' and straight:blue+=60
        if n=='最后一战' and st.get('last_play'):red*=3
        if n=='饱和集' and len(used)==5:red+=4
        if n=='弃子之冠':blue+=20*un_used
        if n=='互斥集' and len(used)>=2 and len(cnt)==len(cards):blue+=60
        # 单个知情者先结算自身乘算，再结算自身额外效果（恐惧/狡猾/愉悦）
        red*=k.get('mult',1)
        blue+=k.get('blue',0);red+=k.get('red',0)
        red*=k.get('joy',1)
    return dict(牌型=name, 计分牌=used, 传闻=blue, 可信度=round(red, 2), 分数=int(blue * red) if offline else round(blue * red))

def solve(hand, st=None, joy=(), discards=4):
    st = st or load_state(); cards = parse(hand) if isinstance(hand, str) else hand; out = []
    for n in range(1, min(5, len(cards)) + 1):
        for ix in combinations(range(len(cards)), n):
            play = [cards[i] for i in ix]
            out.append(dict(位置=[i + 1 for i in ix], 出牌=play, **evaluate(play, st, joy, discards)))
    return sorted(out, key=lambda r: (-r['分数'], len(r['位置'])))

if __name__ == '__main__':
    for r in solve(sys.argv[1])[:int(sys.argv[2]) if len(sys.argv) > 2 else 3]:
        print(json.dumps(r, ensure_ascii=False))
