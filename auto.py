"""SilverPalace 竞秘 full auto. Needs clicker.py running as admin (app.pyw starts it).
Loop: read screen by local OCR -> act. Stops (exit code) on: unknown screen 3x, unknown
rank glyph, lose, run settlement (never auto-confirms), F8 key held.
  python -X utf8 auto.py            # play until the run ends
  python -X utf8 auto.py --rounds 1 # stop after one round (testing)"""
import ctypes, json, os, random, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import look, recog, advise, game
from act import act
from score import RANKS
LOG = os.path.join(HERE, 'auto.log')
_SLOT0 = [277]
SLOT_Y = lambda i: _SLOT0[0] + 63 * i  # knower slots, x=340; 出售 button at (511, slot centre)
def locate_slots():
    """First slot sits 42 px below the 知情者 x/y label; the list moves between screens."""
    lab = next((l for l in look.look()[0] if '知情者' in l['t'] and l['cx'] < 500), None)
    if lab: _SLOT0[0] = lab['cy'] + 42
    return _SLOT0[0]
SHOP_BTNS = [(857, 476), (1397, 476), (857, 698), (1397, 698)]

# name -> knower record. Only items whose effect is modelled in advise.py are bought.
KNOWERS = {
    '偶合之冠': dict(id='even4', pri=6, add=True), '金月之冠': dict(id='moon', pri=6, add=True),
    '穷途之冠': dict(id='qiongtu', pri=7, add=True), '默契之冠': dict(id='pair', pri=5),
    '苦修': dict(id='kuxiu', pri=9, blue=50, mult=1.0), '同盟': dict(id='alliance', pri=8, add=True),
    '辐射': dict(id='radiate', pri=7, add=True), '奇数至上': dict(id='odd', pri=7, blue=50, add=True), '笼络': dict(id='longluo', pri=5, blue=50, add=True),
}
LAGER = {'同心拉格': '同族', '三花拉格': '三方', '四彩拉格': '四家族', '双料拉格': '双发', '连环拉格': '连环'}
LAGER_PRI = {'同族': 8, '双发': 4, '三方': 4}

def log(*a):
    s = time.strftime('%H:%M:%S ') + ' '.join(map(str, a))
    s = re.sub(r'(?i)UID\s*[:：]?\s*\d+', 'UID:****', s)
    try: print(s, flush=True)
    except (UnicodeError, OSError, ValueError): pass  # console code page may lack a character  # never log the account UID
    open(LOG, 'a', encoding='utf-8').write(s + '\n')

def stop_key():
    if (Path(__file__).resolve().parent / 'card.stop').exists():
        return True
    if sys.platform.startswith('linux'):
        return False
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x77) & 0x8000)

def save(st): json.dump(st, open(advise.STATE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

def screen():
    import act as _a; _a.front()  # the Claude window often covers the game: capture only sees what is on top
    lines, _ = look.look(); t = ' | '.join(l['t'] for l in lines)
    if '领取奖励' in t: kind = 'claim'
    elif '重新挑战' in t: kind = 'again'
    elif '对手得分' in t or '回合开始' in t: kind = 'banner'  # may overlap a fading shop / says 胜利奖励: check early
    elif '开始竞秘' in t or ('挑战' in t and '已通关' in t) or '房间效果' in t: kind = 'lobby'  # before shop: room text may say 桌边服务
    elif '桌边服务' in t: kind = 'shop'
    elif '竞秘失败' in t or '失败' in t and '回合' in t: kind = 'lose'
    elif '点击空白处继续' in t or '胜利奖励' in t or '剩余出牌次数' in t: kind = 'win'
    elif '回合开始' in t: kind = 'banner'
    elif ('出牌' in t or '弃牌' in t) and ('对方' in t or '火漆' in t): kind = 'hand'
    elif '开始竞秘' in t or '挑战' in t: kind = 'lobby'
    else: kind = '?'
    return kind, lines, t

# ---------------- hand ----------------
def deck_left(hand):
    full = [r + s for r in RANKS for s in 'MRSF']
    for c in hand:
        if c in full: full.remove(c)
    return full

def discard_plan(cards, st, need, disc):
    """Monte-Carlo: best discard set (<=5 cards) maximizing P(best play >= need)."""
    cands = set()
    for r in advise.solve(cards, st, discards=disc - 1)[:40]:
        keep = set(i - 1 for i in r['位置'])
        drop = tuple(i for i in range(len(cards)) if i not in keep)[:5]
        if drop: cands.add(drop)
    cnt = {}
    for c in cards: cnt[c[0]] = cnt.get(c[0], 0) + 1
    singles = sorted((i for i, c in enumerate(cards) if cnt[c[0]] == 1), key=lambda i: RANKS.index(cards[i][0]))
    if singles: cands.add(tuple(singles[:5]))  # pairs build: keep every pair, fish with the singles
    deck, best = deck_left(cards), (-1, None, 0)
    for drop in cands:
        ok, ev = 0, 0
        for _ in range(25):
            nh = [c for i, c in enumerate(cards) if i not in drop] + random.sample(deck, len(drop))
            sc = advise.solve(nh, st, discards=disc - 1)[0]['分数']; ok += sc >= need; ev += min(sc, need)
        if (ok, ev) > best[::2]: best = (ok, drop, ev)  # hit rate first, then expected (capped) score
    return best[0], best[1]

SEAL_SUIT = {'趋光': 'M', '生息': 'R', '振翅': 'F', '结品': 'S'}
SEAL_KEY = {'趋光': '月牙', '生息': '薇', '振翅': '毛', '结品': '花花'}  # suit-conversion seals: up to 3 chosen cards -> that suit (permanent)

def use_seals(st,cards):
    return False

def do_hand(st, t):
    s, _ = game.status(look.look()[0])
    a, h = game.hand()
    bad = [i + 1 for i, c in enumerate(h) if c['rank_conf'] < 0.8 or c['suit_conf'] < 0.6]
    if not h: return
    if any(c.get('selected') for c in h):  # leftover raised cards (e.g. after a restart) misread: lower them first
        game.select([]); log('放下已选中的牌'); return
    if bad:
        game.cmd_glyphs(); log('STOP 未知点数/花色 卡位', bad, '-> 看 sp_glyphs.png 后 game.py learn'); sys.exit(2)
    cards = [c['card'] for c in h]
    if use_seals(st, cards): return  # hand changed: re-read next loop
    rnd = s.get('round')
    if rnd and rnd != st.get('cur_round'):  # new round: read starting counts from screen, then count ourselves
        p0 = int(s['plays']) if s.get('plays', '').isdigit() and 1 <= int(s['plays']) <= 9 else st.get('max_plays', 4)
        d0 = int(s['discards']) if s.get('discards', '').isdigit() and int(s['discards']) <= 9 else st.get('max_disc', 4)
        st.update(cur_round=rnd, plays=p0, disc=d0, pred=0, max_plays=p0, max_disc=d0)
    m = re.search(r'知情者\s*(\d)\s*[/／]\s*(\d)', t)
    if m:
        st['slots'] = int(m[2])
        if int(m[1]) != len(st['knowers']): log('知情者数量不符', m[1], [k['name'] for k in st['knowers']])
        held = [k['name'] for k in st['knowers']]
        while int(m[1]) < len(st['knowers']):  # a purchase that did not really happen
            log('移除未买到的知情者', st['knowers'].pop()['name'])
        for n in reversed(st.get('owned', [])):  # a bought knower whose rarity tag OCR missed
            if int(m[1]) <= len(st['knowers']): break
            if n in held or '拉格' in n or n in SEALS: continue
            k = dict(KNOWERS.get(n, dict(id='unk'))); k['name'] = n; k.pop('pri', None); k.pop('add', None)
            st['knowers'].append(k); held.append(n); log('补记知情者', n)
            cs = load_cards(); cs.setdefault(n, {})['knower'] = True
            json.dump(cs, open(CARDS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    opp = int(s.get('opp', 0))
    rt = st.get('round_target') or [None, 0]
    if rt[1] and (rt[0] == rnd or not rnd): opp = rt[1]  # banner reading is reliable (round OCR may fail too)
    if rnd:  # OCR sometimes reads the opponent as 5 or 0: fall back to recorded / extrapolated target
        r_, tot_ = rnd.split('/'); tg_ = st.get('targets', {}).get(tot_, {})
        prev_ = tg_.get(str(int(r_) - 1), 0)
        if opp < max(prev_, 100):
            opp = max(tg_.get(r_, 0), int(prev_ * 1.4), 150); log('对方分数读错，按', opp, '估算')
    me = max(int(s['me']) if s.get('me') else 0, st.get('pred', 0))  # OCR may drop digits
    plays, disc = st.get('plays', 4), st.get('disc', 4)
    need = opp - me; st['last_discards'] = disc
    st['last_play'] = plays == 1  # 最后一战: x3 on the round's last play
    best = advise.solve(cards, st, discards=disc)[0]
    log(f"回合{rnd} 手牌 {' '.join(cards)} 我方{me}{'' if s.get('me') else '(预测)'} 需 {need} 出{plays} 弃{disc} 最佳 {best['位置']} {best['牌型']} {best['分数']}")
    has_kuxiu = any(k['id'] == 'kuxiu' for k in st['knowers'])
    per_play = need / max(1, plays)  # what this hand should reach
    keep = 3 if has_kuxiu and best['分数'] * plays >= need else 0  # only bank discards for 苦修 when the round is safe
    want_disc = best['分数'] < need and best['分数'] < per_play * 1.1 and disc > keep
    if want_disc or (best['分数'] < need and plays == 1 and disc > 0):
        ok, drop = discard_plan(cards, st, per_play if plays > 1 else need, disc)
        if drop:
            log('弃牌', [i + 1 for i in drop], f'达标率≈{ok}/25'); game.select([i + 1 for i in drop])
            act('click', *game.DISC_BTN); time.sleep(2.2); st['disc'] = disc - 1; save(st); return
    idx = best['位置']
    if len(idx) < 5 and 'radiate' not in [k['id'] for k in st['knowers']]:  # pad with junk to cycle
        junk = sorted((i for i in range(1, len(cards) + 1) if i not in idx), key=lambda i: (sum(c[0] == cards[i - 1][0] for c in cards) > 1, RANKS.index(cards[i - 1][0])))  # pad with singles first, keep pairs in hand
        idx = sorted(idx + junk[:5 - len(idx)])
    if rnd:  # remember this difficulty's targets, and recent hand strength
        r, total = rnd.split('/'); tg = st.setdefault('targets', {}).setdefault(total, {})
        prev = tg.get(str(int(r) - 1), 0)
        if opp >= max(prev, 1) or int(r) == 1: tg[r] = max(opp, tg.get(r, 0))  # keep the highest sane reading (OCR drops digits)
        st['hands'] = (st.get('hands', []) + [best['分数']])[-8:]
        pt = st.setdefault('played', {}); pt[best['牌型']] = pt.get(best['牌型'], 0) + 1  # which hand types this deck actually makes
    game.select(idx); act('click', *game.PLAY_BTN); time.sleep(5.5)  # rest of the scoring animation is covered by hand()'s stability check
    st['plays'] = plays - 1; st['pred'] = me + best['分数']; save(st)

# ---------------- shop ----------------
def price(btn):
    """Read only the digits, preserving anti-aliased strokes up to OCR."""
    from PIL import Image, ImageOps
    x, y = btn
    path = os.path.join(game.tempfile.gettempdir(), 'sp_price.png')
    with Image.open(game.SHOT) as frame:
        roi = frame.crop((x-36, y-12, x-5, y+12))
    gray = ImageOps.autocontrast(roi.convert('L'))
    gray.resize((gray.width*5, gray.height*5), Image.Resampling.LANCZOS).save(path)
    lines = look.ocr(path, 'en-US')
    if len(lines) == 1:
        price_text = lines[0]['t'].strip()
        if re.fullmatch(r'[1-9]|1[0-8]', price_text):
            return int(price_text)
    return 99

def reorder(st):
    """Additive knowers above multiplicative ones: bubble each 'add' knower above kuxiu/pair."""
    ks = st['knowers']; locate_slots()
    for _ in range(len(ks)):
        for i in range(1, len(ks)):
            if KNOWERS.get(ks[i]['name'], {}).get('add') and ks[i - 1]['id'] in ('kuxiu', 'pair'):
                act('drag', 340, SLOT_Y(i), 340, SLOT_Y(i - 1) - 10); time.sleep(1.2)
                ks[i - 1], ks[i] = ks[i], ks[i - 1]; log('排序', [k['name'] for k in ks]); break
        else: return

def do_shop(st):
    for r in range(5):
        money = shop_once(st)
        if r == 4 or money is None or money < 20: break  # rerolls ate the whole budget: only with spare money
        m0 = money; act('click', 748, 967); time.sleep(2.5)  # 更换 (reroll)
        m1 = game.money(); log('刷新商店', m0, '->', m1)
        if m1 is None or m1 >= m0: break
    act('click', 1203, 967)  # 下一回合: the round banner with 对手得分 shows only briefly, catch it
    seen = []
    for _ in range(8):
        time.sleep(0.7); kind, lines, t = screen(); seen.append(kind)
        if kind == 'banner': read_banner(st, lines, t); break
    else: log('横幅未捕获', seen)
    time.sleep(1)

def held_pri(st, k):
    """Current value of a held knower, judged like a shop card (route-aware)."""
    c = load_cards().get(k['name'], {})
    base = c.get('pri', 3); a, tags = cur_arch(st), c.get('arch', [])
    if a and tags: base += 3 if a in tags else -5  # off-route cards are dead weight once the route is set
    if k['id'] == 'kuxiu': base += 3  # grown multiplier is worth more than its card value
    return base

def sell_weakest(st, new_pri):
    """Sell the weakest held knower if the new card is clearly better (>= +3). Shop slots x=340,y=280+63i."""
    ks = st['knowers']
    can = [j for j in range(len(ks)) if not re.search('宿命|无.{0,2}卖出|卖出或', load_cards().get(ks[j]['name'], {}).get('desc', ''))]  # 宿命: cannot be sold
    if not can: return False
    i = min(can, key=lambda j: held_pri(st, ks[j]))
    r, tot = map(int, st.get('cur_round', '0/0').split('/'))
    margin = 2 if r * 2 < tot else (0 if forecast(st)[2] else 1)  # later rounds: upgrade more eagerly, most when score is short
    if new_pri < held_pri(st, ks[i]) + max(margin, 1): return False  # always strictly better
    y, shown = None, ''; locate_slots()
    for j in [i] + [j for j in range(len(ks)) if j != i]:  # game order may differ from ours: find the slot by its popup name
        yj = SLOT_Y(j); act('click', 340, yj); time.sleep(0.9)
        txt = ''.join(l['t'] for l in look.look((400, yj + 15, 760, yj + 140))[0]).replace(' ', '')
        if ks[i]['name'][:2] in txt[:12]: y, shown = yj, txt; break
        act('click', 960, 560); time.sleep(0.5)
    if y is None: log('出售取消: 找不到', ks[i]['name']); return False
    if re.search('宿命|无.{0,2}卖出|卖出或', shown):  # fated knower: remember and skip
        cs = load_cards(); c = cs.setdefault(ks[i]['name'], {}); c['desc'] = c.get('desc', '') + ' 宿命'
        json.dump(cs, open(CARDS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        log('宿命不可卖', ks[i]['name']); act('click', 960, 560); time.sleep(0.6); return sell_weakest(st, new_pri)
    if ks[i]['name'][:2] not in shown:
        log('出售取消: 弹窗不符', ks[i]['name'], '|', shown[:60]); act('click', 960, 560); time.sleep(0.6); return False
    act('click', 511, y); time.sleep(1.5)
    lab = next((l['t'] for l in look.look()[0] if '知情者' in l['t']), '')
    m = re.search(r'(\d)\s*[/／]', lab)
    if not m or int(m[1]) >= len(ks):  # count did not drop: the sale did not happen
        log('出售失败', ks[i]['name'], '|', lab, 'y', y); act('click', 1750, 760); time.sleep(0.6)
        cs = load_cards(); c = cs.setdefault(ks[i]['name'], {}); c['desc'] = c.get('desc', '') + ' 宿命'  # treat as unsellable from now on
        json.dump(cs, open(CARDS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); return False
    log('出售', ks[i]['name'], '价值', held_pri(st, ks[i]), '-> 换更好的', new_pri)
    st.setdefault('owned', []).remove(ks[i]['name']) if ks[i]['name'] in st.get('owned', []) else None
    ks.pop(i); save(st); return True

def read_banner(st, lines, t):
    """Round-start banner shows 对手得分 clearly: record it as this round's target."""
    lab = next((l for l in lines if '对手得分' in l['t']), None)
    m = re.search(r'回合\s*(\d+)\s*[/／]\s*(\d+)', t)
    if lab and m:
        v = game.read_num((lab['cx'] + 120, lab['cy'] - 28, lab['cx'] + 420, lab['cy'] + 28), grab=False)
        if v and v >= 100:
            st.setdefault('targets', {}).setdefault(m[2], {})[m[1]] = v; st['round_target'] = [f'{m[1]}/{m[2]}', v]; save(st); log('本回合目标', m[1], v)

def kcount():
    lab = next((l['t'] for l in look.look()[0] if '知情者' in l['t']), '')
    m = re.search(r'(\d)\s*[/／]\s*(\d)', lab) or re.search(r'(\d)\s*[/／]', lab)
    if m and m.lastindex == 2 and STATE_REF: STATE_REF['slots'] = int(m[2])  # this character's slot cap (e.g. 阿芙 has 6)
    return int(m[1]) if m else None

STATE_REF = {}

def shop_once(st):
    global STATE_REF; STATE_REF = st
    lines, _ = look.look(); money = game.money()
    items = []
    for b in SHOP_BTNS:  # title sits ~(-210,-167) from its buy button
        name = min(lines, key=lambda l: abs(l['cx'] - (b[0] - 211)) + abs(l['cy'] - (b[1] - 167)))
        if abs(name['cy'] - (b[1] - 167)) > 25 or '暂无' in name['t'] or '暫无' in name['t']: continue
        desc = ' '.join(l['t'] for l in lines if 0 < l['cy'] - name['cy'] < 120 and abs(l['cx'] - name['cx']) < 330)
        tag = any(re.search('普通|稀有|至高|传说|史诗|罕见', l['t']) and abs(l['cy'] - name['cy']) < 20
                  and 100 < l['cx'] - name['cx'] < 330 for l in lines)  # rarity tag => knower card
        items.append(dict(name=re.sub(r'[^一-鿿]', '', name['t']), btn=b, price=price(b), desc=desc, knower=tag))
    catalog(items)
    cap, nxt, danger = forecast(st)
    log('预测', f'每回合约 {cap}', f'下回合目标 {nxt or "未知"}', '⚠吃紧,先买即时战力' if danger else '')
    log('商店', money, [(i['name'], i['price'], pri(i, st)) for i in items])
    if money is None: money = 999  # unreadable: try anyway, verify each purchase below
    comfy = comfortable(st)
    if comfy: log('分数够用，只买强卡')
    for it in sorted(items, key=lambda i: -pri(i, st)):
        p = pri(it, st)
        if p <= 0 or (it['price'] > money and not (it['price'] == 99 and p >= 6)): continue  # 99 = price unread: still try strong cards, the money check below verifies
        if comfy and p < 7: continue  # build already enough: keep clues for strong cards only
        is_k = bool(it['name'] in KNOWERS or it.get('knower') or load_cards().get(it['name'], {}).get('knower'))
        fated = re.search('宿命|无.{0,2}卖出|卖出或', it.get('desc', '') + load_cards().get(it['name'], {}).get('desc', ''))
        filler = not comfy and is_k and not fated and p >= 2 and len(st['knowers']) < st.get('slots', 5) and it['price'] <= 5  # short on score: cheap knower now, sell later
        if p < 4 and not filler: continue  # coach: spare money never justifies a weak / off-route card  # weak card: only with spare money
        if (it['name'] in KNOWERS or it.get('knower') or load_cards().get(it['name'], {}).get('knower')) and len(st['knowers']) >= st.get('slots', 5):
            if not sell_weakest(st, p): continue
        c0 = kcount(); m0 = game.money(); m0 = m0 if m0 is not None else (money if money != 999 else None)
        act('click', *it['btn']); time.sleep(2); m1 = game.money()
        if m0 is not None and m1 is not None and m1 >= m0: time.sleep(1.5); m1 = game.money()  # money label updates late
        if m0 is not None and m1 is not None and m1 >= m0:
            log('未买到(钱不够?)', it['name'], it['price'], m0, m1)
            if m0 >= it['price'] and '拉格' not in it['name'] and len(st['knowers']) >= st.get('slots', 5):
                cs = load_cards(); cs.setdefault(it['name'], {})['knower'] = True  # refused for full slots -> it is a knower
                json.dump(cs, open(CARDS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); log('标记为知情者', it['name'])
            continue
        money = m1 if m1 is not None else money - it['price']
        c1 = kcount()
        if c0 is not None and c1 is not None:  # ground truth: did the 知情者 count go up?
            it['knower'] = c1 > c0; cs = load_cards(); cs.setdefault(it['name'], {})['knower'] = it['knower']
            json.dump(cs, open(CARDS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        st.setdefault('owned', []).append(it['name'])
        if it['name'] in SEAL_SUIT: st.setdefault('seals', []).append(it['name'])
        log('购买', it['name'], it['price'], '余', m1, '路线', cur_arch(st))
        lv = re.search(r'提升(\S{2,4}?)等级', it['desc'].replace(' ', ''))
        if lv and lv[1] in advise.BASE:  # lager: hand-type upgrade
            m = re.search(r'\+\s*(\d+)\s*传闻.*?\+\s*(\d+)\s*可信', it['desc'])
            h = lv[1]; b0, r0 = st['levels'].get(h, advise.BASE[h])
            if m: st['levels'][h] = [b0 + int(m[1]), r0 + int(m[2])]
            elif h in ('成对', '双发', '同族'): st['levels'][h] = [b0 + {'成对': 15, '双发': 20, '同族': 15}[h], r0 + (3 if h == '同族' else 2)]  # OCR garbles the digits
        elif p == 10:
            log('永久增益', it['name'], it['desc'])
            if re.search(r'知情者', it['desc']): st['slots'] = st.get('slots', 5) + 1
        elif it.get('knower') if c0 is not None and c1 is not None else (it['name'] in KNOWERS or it.get('knower') or load_cards().get(it['name'], {}).get('knower')):
            k = dict(KNOWERS.get(it['name'], dict(id='unk', pri=3))); k['name'] = it['name']; k.pop('pri', None); k.pop('add', None)
            st['knowers'].append(k); reorder(st)
        save(st)
    return money

CARDS = os.path.join(HERE, 'cards.json'); CARD_IMG = os.path.join(HERE, 'catalog')

def load_cards():
    return json.load(open(CARDS, encoding='utf-8')) if os.path.exists(CARDS) else {}

def catalog(items):
    """Record every shop item seen: name, price, rarity tag, OCR description, card image."""
    from PIL import Image
    os.makedirs(CARD_IMG, exist_ok=True); cards = load_cards(); im = Image.open(game.SHOT)
    fresh = [it['name'] for it in items if it['name'] and 'pri' not in cards.get(it['name'], {})]
    for it in items:
        n = it['name']
        if not n: continue
        c = cards.setdefault(n, dict(price=it['price'], knower=it['knower'], desc=it['desc'], seen=0))
        c['seen'] += 1
        if len(it['desc']) > len(c.get('desc', '')): c['desc'] = it['desc']
        if c.get('price', 99) == 99: c['price'] = it['price']
        p = os.path.join(CARD_IMG, n + '.png')
        if not os.path.exists(p):
            x, y = it['btn']; im.crop((x - 415, y - 195, x + 90, y + 15)).save(p)
            log('新卡', n, it['price'], '知情者' if it['knower'] else '', it['desc'])
    json.dump(cards, open(CARDS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if fresh and '--no-wait' not in sys.argv:  # give the reviewer time to set pri for unreviewed cards
        log('等待评估新卡', fresh); time.sleep(12)

PERM = r'手牌上限|手牌数量\s*\+|出牌次数\s*\+|弃牌次数\s*\+|知情者(栏位|上限|数量上限)'
SEALS = '取悦 衰变 生息 嬗变 矫饰 炼金 献礼 趋光 熄迹'.split()

ARCH_KW = [('同族', r'同族|族中秘闻|花色|族色'), ('连环', r'连环'), ('三条', r'三方|三二互证|四家族|三位'), ('两对', r'双发|成对')]

def arch_of(name, desc=''):
    """Which build(s) a card serves; [] = generic. cards.json 'arch' overrides keyword guess."""
    c = load_cards().get(name, {})
    if 'arch' in c: return c['arch']
    d = name + (desc or c.get('desc', ''))
    return [a for a, kw in ARCH_KW if re.search(kw, d)]

def cur_arch(st):
    """Build this run is committed to: tally owned cards (knower 2, other 1); None until one leads."""
    tally = {a: 0 for a, _ in ARCH_KW}
    T2A = {'同族': '同族', '族中秘闻': '同族', '连环': '连环', '成对': '两对', '双发': '两对', '三方': '三条', '三二互证': '三条', '四家族': '三条'}
    for h, c in st.get('played', {}).items():  # follow what the hands really play (0.5 per play)
        if h in T2A: tally[T2A[h]] += 0.5 * c
    for n in st.get('owned', []):
        w = 2 if n in [k['name'] for k in st['knowers']] else 1
        for a in arch_of(n): tally[a] += w
    return '同族'  # coach decision: flush build (base 50x6 vs pair 30x2; 同心拉格 shows up most; 同盟 makes flushes easy)
    top = sorted(tally.items(), key=lambda kv: -kv[1])
    return top[0][0] if top[0][1] >= 2 and top[0][1] > top[1][1] else None

ECON_OR_SLOW = r'线索|回合结束时|获得\s*[x×十+]|每打出\s*\d+\s*次'  # money or slow-growing cards

def forecast(st):
    """(capacity per round, next target) -> danger if capacity < 1.2 x next target."""
    hands = st.get('hands', [])
    cap = st.get('max_plays', 4) * sorted(hands)[len(hands) // 2] if hands else 0  # median hand x plays per round
    rnd = st.get('cur_round', '0/0'); r, total = map(int, rnd.split('/'))
    nxt = st.get('targets', {}).get(str(total), {}).get(str(r + 1))
    return cap, nxt, bool(nxt and cap < 1.2 * nxt)

def comfortable(st):
    """Current build already beats the target two rounds ahead with margin -> no need to buy filler."""
    cap, nxt, _ = forecast(st)
    r, total = map(int, st.get('cur_round', '0/0').split('/'))
    tg = st.get('targets', {}).get(str(total), {})
    ahead = max([tg.get(str(x), 0) for x in range(r + 1, min(r + 3, total) + 1)] + [0]) or (nxt and nxt * 1.5)  # biggest of the next 3 targets
    return bool(ahead and cap >= 1.3 * ahead)

def pri(it, st):
    base = base_pri(it, st)
    if base <= 0 or base >= 10: return base
    is_k = it.get('knower') or load_cards().get(it['name'], {}).get('knower')
    if is_k and len(st['knowers']) < st.get('slots', 5) - 2: base += 2  # coach: fill knower slots first, they carry the score
    if '拉格' in it['name'] and sum('拉格' in n for n in st.get('owned', [])) >= 2: base -= 2  # enough levels; power comes from knowers
    r, total = map(int, st.get('cur_round', '0/0').split('/'))
    d0 = it.get('desc', '') + load_cards().get(it['name'], {}).get('desc', '')
    if re.search(ECON_OR_SLOW, d0):  # money / growth: great early, useless late
        if total and r <= total // 3: base += 2
        elif forecast(st)[2]: base -= 4
    if re.search(r'[x×]\s*[1-9]', d0.split('狡猾')[0].split('恐惧')[0].split('愉悦')[0].split('怵悦')[0]): base += 1  # real multiplier
    a, tags = cur_arch(st), arch_of(it['name'], it.get('desc', ''))
    if a and tags: base += 3 if a in tags else -5  # off-route cards are dead weight once the route is set
    d = it.get('desc', '') + load_cards().get(it['name'], {}).get('desc', '')
    if re.search('宿命|无.{0,2}卖出|卖出或', d) and it.get('knower', True): return min(base - 4, 2) if base < 9 else base - 2  # fated: locks a slot all run, almost never buy  # fated: locks a slot for the whole run
    return base

def base_pri(it, st):
    n, d = it['name'], it.get('desc', '')
    manual = load_cards().get(n, {}).get('pri')  # priorities I set after analysing the catalog
    if manual is not None:
        held = n in [k['name'] for k in st['knowers']]
        return 0 if held else manual
    if re.search(PERM, d) and not it.get('knower') and '这名知情者' not in d: return 10  # permanent upgrade (hand size / plays / slots)
    if '拉格' in n or re.search(r'提升\S{2,4}等级', d): return 6  # any hand-type upgrade, permanent
    if n in SEAL_SUIT: return 0  # user: no seals at all (2 slots, early rounds don't need them, money goes to knowers)
    if n in SEALS: return 0
    if n in KNOWERS and n not in [k['name'] for k in st['knowers']]: return KNOWERS[n]['pri']
    if n in LAGER: return LAGER_PRI.get(LAGER[n], 0)
    if (n.endswith('之冠') or it.get('knower')) and n not in [k['name'] for k in st['knowers']]:
        KNOWERS[n] = dict(id='unk', pri=3); return 3  # unmodelled crown: still helps, score model ignores it
    return 0  # seals / unknown: skip (logged)

# ---------------- main ----------------
def main():
    import pilot
    pilot.run()

if __name__=="__main__": main()
