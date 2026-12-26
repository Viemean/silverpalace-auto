"""Offline win-rate simulator for 竞秘 / 红藤秘弈.

Plays whole runs locally with the same decision code the bot uses in the game:
  strategy.plan   -> play or discard, which cards
  market.offers / market.affordable -> what to buy, when to reroll
  advise.evaluate -> the score of a hand (the simulator trusts this model)
The round and shop loops mirror pilot.hand() and pilot.shop(), including how
pilot.py grows 双射之冠 / 饱和集 / 苦修 between hands.

Game numbers the code cannot know (targets, 出牌/弃牌 per round, money per
round, reroll price, how often each card is offered) are placeholders unless
you pass --log auto.log: then they are read from your real runs, and your real
win rate and per-round pass rates are printed next to the simulated ones.
Knower editions (恐惧/狡猾/愉悦) are never in the log and stay guessed.

  python simulate.py --log auto.log     # calibrate from real runs, compare
  python simulate.py                    # placeholder numbers
  python simulate.py -n 2000 -j 8       # more runs, 8 processes
  python simulate.py --plays 4 --income 5 --verbose 1
"""
import argparse, json, os, random, sys, time
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import advise, market, strategy
from score import RANKS

# Placeholder targets for 14 rounds. Use --log auto.log for real ones.
TARGETS = [150, 225, 300, 1100, 1650, 3150, 3500, 6000, 8100, 10900, 14700, 19900, 26800, 36200]
SLOTS = [(857, 476), (1397, 476), (857, 698), (1397, 698)]
EDITIONS = [('恐惧：传闻+50', .2), ('狡猾：可信度+10', .2), ('愉悦：可信度×1.5', .1)]


def catalog():
    """Shop pool from cards.json: only items the bot can recognise matter, the rest are fillers."""
    with open(os.path.join(HERE, 'cards.json'), encoding='utf-8-sig') as f:
        cards = json.load(f)
    pool = []
    for name, c in cards.items():
        seen = c.get('seen') or 1
        price = c.get('price') or 99
        if name in market.LAGER:
            hand = market.LAGER[name][0]
            desc = f'提升{hand}等级'
            price = 3 if price == 99 else price
        else:
            desc = '宿命' if '宿命' in c.get('desc', '') else ''
            if price == 99: price = 8  # unread in the catalog (e.g. 亲与爱)
        pool.append((name, seen, price, desc, bool(c.get('knower'))))
    return pool


POOL = catalog()
CATALOG_BY_NAME = {item[0]:item for item in POOL}
WEIGHTS = [p[1] for p in POOL]


def reweigh(counts):
    """Shop pool weighted by offer counts from auto.log instead of cards.json 'seen'. Unknown names are fillers."""
    known = {p[0] for p in POOL}
    pool = POOL + [(n, 0, 99, '', False) for n in counts if n not in known]
    return pool, [counts.get(p[0], 0) for p in pool]


def draw_offer(rng, pool=POOL, weights=WEIGHTS):
    name, _, price, desc, knower = rng.choices(pool, weights)[0]
    if knower:
        roll = rng.random()
        for text, p in EDITIONS:
            if roll < p: desc += text; break
            roll -= p
    return dict(name=name, price=price, desc=desc)


def screen(shop):
    """Fake OCR lines laid out the way market.offers() reads the shop."""
    ls = []
    for (x, y), item in zip(SLOTS, shop):
        if item is None: continue
        ls.append(dict(t=item['name'], cx=x - 211, cy=y - 167))
        if item['desc']: ls.append(dict(t=item['desc'], cx=x - 100, cy=y - 100))
    return ls


class Run:
    def __init__(self, cfg, seed, log=None):
        self.cfg = cfg; self.rng = random.Random(seed); self.log = log or (lambda *a: None)
        self.money = cfg.money; self.pool = getattr(cfg, 'pool', None) or (POOL, WEIGHTS)
        self.st = dict(moon_feather=getattr(cfg, 'moon_feather', False), levels={}, knowers=[], seals=[], last_discards=cfg.disc, max_disc=cfg.disc,
                       max_plays=cfg.plays, slots=cfg.slots, targets={}, owned=[], played={})

    def hand_size(self):
        return self.cfg.hand + sum(k['name'] == '特权' for k in self.st['knowers'])

    # ---- one round, as in pilot.hand() ----
    def misread(self, opp):
        """What the bot thinks the target is. With --misread P, one digit is dropped or doubled."""
        if self.rng.random() >= self.cfg.misread: return opp
        d = str(opp); i = self.rng.randrange(len(d))
        seen = int(d[:i] + d[i + 1:]) if self.rng.random() < .5 else int(d[:i] + d[i] + d[i:])
        return opp if seen < 100 else seen  # pilot refuses a target under 100 and re-reads

    def score_play(self, chosen):
        return advise.evaluate(chosen, self.st, discards=self.st["disc"])

    def round(self, rnd, total, opp):
        st = self.st
        st.update(cur_round=f'{rnd}/{total}', disc=st['max_disc'], plays=st['max_plays'], pred=0, seen=[])
        deck = strategy.unseen([], st); self.rng.shuffle(deck)
        order = lambda c: (-RANKS.index(c[0]), c[1])  # the game shows the hand sorted high to low
        hand = sorted(deck[:self.hand_size()], key=order); deck = deck[self.hand_size():]
        me = 0; seen = self.misread(opp)
        if seen != opp: self.log(f'  目标读错 {opp} -> {seen}')
        while me < opp:
            if st['plays'] < 1: return me
            if me >= seen:  # pilot: my score >= target but no victory screen -> it stops (分数异常)
                self.aborted = True; return me
            st['last_play'] = st['plays'] == 1
            action, idx, best = getattr(self, 'decide', strategy.plan)(hand, st, seen - me)
            chosen = [hand[i - 1] for i in idx]
            if action == 'play':
                got = self.score_play(chosen)
                me += got['分数']
                un_used = len(chosen) - len(got['计分牌'])
                for k in st['knowers']:  # pilot.py grows these after each play
                    if k['name'] == '双射之冠' and got['牌型'] in strategy.PAIR: k['red'] = k.get('red', 0) + 8
                    if k['name'] == '饱和集' and len(got['计分牌']) == 5: k['red'] = k.get('red', 0) + 4
                    if k['name'] == '孤行之冠' and un_used > 0: k['red'] = k.get('red', 0) + 4 * un_used
                    if k['name'] == '稳定结构' and un_used == 2: k['red'] = k.get('red', 0) + 10
                st['plays'] -= 1; st['played'][got['牌型']] = st['played'].get(got['牌型'], 0) + 1
                self.log(f'  {rnd} {me}/{opp} 出 {" ".join(chosen)} {got["牌型"]} {got["分数"]}')
            else:
                st['disc'] -= 1
                self.log(f'  {rnd} {me}/{opp} 弃 {" ".join(chosen)}')
            st['seen'].extend(chosen)
            left = [c for i, c in enumerate(hand, 1) if i not in idx]
            need = self.hand_size() - len(left)
            hand = sorted(left + deck[:need], key=order); deck = deck[need:]
        for k in st['knowers']:  # victory page, as in pilot.run()
            if k['name'] == '苦修' and st['disc'] >= 3: k['mult'] = round(k.get('mult', 1) + .3, 2)
        return me

    def income(self):
        c = self.cfg
        gain = c.income + c.per_play * self.st['plays'] + min(c.interest_cap, self.money // 5 * c.interest)
        gain += 4 * sum(k['name'] == '白银生长' for k in self.st['knowers'])
        self.money += gain

    # ---- shop, as in pilot.shop() ----
    def extra_purchase(self, shop):
        """Optional offline policies may trade after ordinary purchases."""
        return False

    def draw_shop(self):
        if getattr(self.cfg, 'shop_screens', None):
            names = self.rng.choice(self.cfg.shop_screens)
            return [draw_offer(self.rng, [CATALOG_BY_NAME.get(n,(n,1,99,'',False))], [1])
                    for n in names]
        return [draw_offer(self.rng, *self.pool) for _ in SLOTS]

    def shop_rows(self, shop):
        return market.offers(self.st, screen(shop))

    def shop(self):
        st = self.st; shop = self.draw_shop()
        refreshes = 0
        for turn in range(7):
            rows = self.shop_rows(shop)
            for w, n, x, y, rec in rows:
                slot = SLOTS.index((x, y)); cost = shop[slot]['price']
                if not market.affordable(w, cost, self.money, rec, True): continue
                self.money -= cost; shop[slot] = None
                if rec: st['knowers'].append(rec)
                else:
                    h, b, r = market.LAGER[n]; a, c = st['levels'].get(h, advise.BASE[h]); st['levels'][h] = [a + b, c + r]
                st['owned'].append(n); self.log(f'  买 {n} {cost} 余 {self.money}')
                break
            else:
                if self.extra_purchase(shop):
                    continue
                if market.should_reroll(st, self.money, turn, refreshed=bool(refreshes)):
                    price = self.cfg.reroll + (refreshes if st.get('moon_feather') else 0)
                    self.money -= price
                    refreshes += 1
                    shop = self.draw_shop()
                    for k in st['knowers']:
                        if k['name'] == '好事之徒':
                            k['blue'] = k.get('blue', 0) + 20; k['mult'] = round(k.get('mult', 1.0) + .1, 2)
                    self.log(f'  刷新 余 {self.money}')
                    continue
                return

    def play(self):
        targets = self.cfg.targets; total = len(targets); self.aborted = False
        for rnd, opp in enumerate(targets, 1):
            me = self.round(rnd, total, opp)
            self.log(f'回合 {rnd}/{total} 目标 {opp} 得分 {me} 钱 {self.money} 知情者 {[k["name"] for k in self.st["knowers"]]}')
            if me < opp:
                return dict(won=False, lost_at=rnd, aborted=self.aborted, knowers=len(self.st['knowers']), owned=self.st['owned'])
            if rnd == total: break
            self.income(); self.shop()
        return dict(won=True, lost_at=None, knowers=len(self.st['knowers']), owned=self.st['owned'])


def parse_log(path):
    """Real runs from auto.log (pilot.py + campaign.py lines).
    Returns game numbers for the simulator and the real outcome of every finished run."""
    import ast, re, statistics as stat
    targets, starts, shop_money, offers, rerolls, income, runs = {}, [], [], Counter(), [], [], []
    run = None; last_money = None; prev = None  # prev: what the last shop line was after ('shop' / 'buy')
    rnd = None; hand_targets = {}
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            line = line.rstrip('\n'); body = line[9:] if re.match(r'\d\d:\d\d:\d\d ', line) else line
            m = re.match(r'目标已核对 (\d+)/(\d+) (\d+)', body)
            if m:
                targets.setdefault(int(m[2]), {}).setdefault(int(m[1]), []).append(int(m[3])); continue
            m = re.match(r'(\d+)/(\d+) (\d+) / (\d+) 出弃 (\d+) (\d+) ', body)
            if m:
                r, n = int(m[1]), int(m[2])
                if run is None or (r == 1 and int(m[3]) == 0 and run['reached'] > 1):
                    run = dict(reached=1, total=n, won=None); runs.append(run)
                if r != rnd and int(m[3]) == 0:
                    starts.append((int(m[5]), int(m[6])))
                    hand_targets.setdefault(n, {}).setdefault(r, []).append(int(m[4]))  # logs older than 目标已核对
                run['reached'] = max(run['reached'], r); run['total'] = n
                rnd = r
                continue
            if body.startswith('胜利'): prev = 'won'; continue
            m = re.match(r'商店 (\d+) (\[.*?\]) ', body)
            if m:
                money = int(m[1])
                if prev == 'won' and last_money is not None and rnd and rnd > 1:
                    income.append(money - last_money)
                if prev in ('won', None):
                    shop_money.append((rnd, money))
                elif prev == 'shop' and last_money is not None and last_money > money:
                    rerolls.append(last_money - money)
                if prev != 'buy':
                    try: titles = ast.literal_eval(m[2])
                    except (ValueError, SyntaxError): titles = []
                    for t in titles:
                        t = re.sub('[^一-鿿]', '', t)
                        if len(t) >= 2: offers[t] += 1
                last_money = money; prev = 'shop'; continue
            m = re.match(r'买入 (\S+) (\d+) (\d+)', body)
            if m: last_money = int(m[3]); prev = 'buy'; continue
            if body.startswith('通关') and run: run['won'] = True; run = None
            elif (body.startswith('失败') or body.startswith('单局结束，失败')) and run: run['won'] = False; run = None
            elif body.startswith('开新局'): run = None; last_money = None; prev = None
    out = dict(runs=[r for r in runs if r['won'] is not None])
    if not targets: targets = hand_targets; out['targets_from'] = '出弃'
    if targets:
        n = max(targets, key=lambda k: sum(map(len, targets[k].values())))
        # Targets are read by OCR: take the reading seen most often, and show rounds where readings disagree.
        out['targets'] = [Counter(targets[n][r]).most_common(1)[0][0] for r in sorted(targets[n]) if r <= n]
        out['disagree'] = {r: dict(Counter(v).most_common(4)) for r, v in sorted(targets[n].items()) if len(set(v)) > 1}
        out['complete'] = sorted(targets[n]) == list(range(1, n + 1))
        out['runs'] = [r for r in out['runs'] if r['total'] == n]
    if starts:
        out['plays'] = Counter(p for p, _ in starts).most_common(1)[0][0]
        out['disc'] = Counter(d for _, d in starts).most_common(1)[0][0]
    if income: out['income'] = round(stat.median(income))
    if rerolls: out['reroll'] = round(stat.median(rerolls))
    first = [m for r, m in shop_money if r == 1]
    if first and income: out['money'] = max(0, round(stat.median(first)) - out['income'])
    if offers: out['offers'] = offers
    return out


def real_report(runs, total):
    n = len(runs); wins = sum(r['won'] for r in runs)
    print(f'真实 {wins}/{n} = {wins / n:.1%}' if n else '真实: 日志里没有完整的局')
    return Counter(r['reached'] for r in runs if not r['won'])


def one(args):
    cfg, seed = args
    return Run(cfg, seed).play()


def simulate(cfg, runs, seed=0, jobs=1):
    work = [(cfg, seed * 1_000_003 + i) for i in range(runs)]
    if jobs > 1:
        from multiprocessing import Pool
        with Pool(jobs) as pool: return pool.map(one, work, chunksize=4)
    return [one(w) for w in work]


def report(results, total, real=None):
    n = len(results); wins = sum(r['won'] for r in results)
    se = (wins / n * (1 - wins / n) / n) ** .5
    print(f'模拟 {wins}/{n} = {wins / n:.1%} (±{1.96 * se:.1%})')
    stuck = sum(r.get('aborted', False) for r in results)
    if stuck: print(f'其中 {stuck} 局因目标读低而停下（分数异常）')
    lost = Counter(r['lost_at'] for r in results if not r['won'])
    alive = n; ralive = len(real['runs']) if real else 0
    rlost = Counter(r['reached'] for r in real['runs'] if not r['won']) if real else {}
    print('回合  目标   模拟到达 通过率' + ('   真实到达 通过率' if real else ''))
    for rnd in range(1, total + 1):
        if not alive and not ralive: break
        row = f'{rnd:>4} {cfg_targets[rnd - 1]:>6}  {alive:>6}  {1 - lost[rnd] / alive:>5.0%}' if alive else f'{rnd:>4} {cfg_targets[rnd - 1]:>6}  {0:>6}      -'
        if real: row += f'   {ralive:>6}  {1 - rlost[rnd] / ralive:>5.0%}' if ralive else f'   {0:>6}      -'
        print(row)
        alive -= lost[rnd]; ralive -= rlost.get(rnd, 0)
    buys = Counter(name for r in results for name in r['owned'])
    print('常买', ', '.join(f'{k}×{v}' for k, v in buys.most_common(12)))


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--log', help='auto.log: read game numbers and real results from it')
    p.add_argument('-n', '--runs', type=int, default=400)
    p.add_argument('-j', '--jobs', type=int, default=os.cpu_count() or 1)
    p.add_argument('--seed', type=int, default=0)
    p.add_argument('--targets', type=lambda s: [int(x) for x in s.split(',')], default=TARGETS)
    p.add_argument('--scale', type=float, default=1.0, help='multiply every target (stress test)')
    p.add_argument('--plays', type=int, default=3, help='出牌次数 per round')
    p.add_argument('--disc', type=int, default=3, help='弃牌次数 per round')
    p.add_argument('--moon-feather', action='store_true', help='库拉蒂：26 张月亮和 26 张羽毛')
    p.add_argument('--hand', type=int, default=8, help='手牌上限')
    p.add_argument('--slots', type=int, default=6, help='知情者格子 (阿芙 6)')
    p.add_argument('--money', type=int, default=4, help='starting 秘密线索')
    p.add_argument('--income', type=int, default=4, help='base reward per round won')
    p.add_argument('--per-play', type=int, default=1, help='reward per unused play')
    p.add_argument('--interest', type=int, default=1, help='per 5 held')
    p.add_argument('--interest-cap', type=int, default=5)
    p.add_argument('--reroll', type=int, default=5, help='price of 更换')
    p.add_argument('--misread', type=float, default=0, metavar='P', help='chance per round that the bot misreads the target')
    p.add_argument('--verbose', type=int, default=0, metavar='N', help='print N runs hand by hand instead')
    return p


cfg_targets = TARGETS


def apply_log(cfg, argv):
    """Numbers from the log, unless the same flag was given on the command line."""
    real = parse_log(cfg.log); given = ' '.join(argv)
    for key, flag in [('targets', '--targets'), ('plays', '--plays'), ('disc', '--disc'), ('income', '--income'),
                      ('reroll', '--reroll'), ('money', '--money')]:
        if key in real and flag not in given: setattr(cfg, key, real[key])
    if 'income' in real and '--per-play' not in given: cfg.per_play = 0  # the median already includes them
    if 'income' in real and '--interest' not in given: cfg.interest = 0
    if 'offers' in real: cfg.pool = reweigh(real['offers'])
    if 'targets' not in real: print('注意: 日志里没有目标分，用的是占位目标')
    elif real.get('targets_from'): print('注意: 日志里没有「目标已核对」行（旧版本日志），目标分取自每回合第一手的「出弃」行')
    for r, v in real.get('disagree', {}).items(): print(f'回合 {r} 目标读数不一致: {v}  (用 {real["targets"][r - 1]})')
    print('从日志读到:', {k: v for k, v in real.items() if k not in ('runs', 'offers', 'disagree')},
          f'商店出货 {sum(real.get("offers", {}).values())} 次')
    if real.get('complete') is False: print('注意: 不是每一回合都有目标分记录，缺的回合用不了')
    return real


if __name__ == '__main__':
    cfg = parser().parse_args(); real = None
    if cfg.log: real = apply_log(cfg, sys.argv[1:])
    cfg.targets = [round(t * cfg.scale) for t in cfg.targets]; cfg_targets = cfg.targets
    if cfg.verbose:
        for i in range(cfg.verbose):
            print(f'=== run {i} ==='); print(Run(cfg, cfg.seed * 1_000_003 + i, print).play())
    else:
        t = time.time(); res = simulate(cfg, cfg.runs, cfg.seed, cfg.jobs)
        report(res, len(cfg.targets), real); print(f'{time.time() - t:.0f}s')
