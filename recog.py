"""Recognise the hand from a game screenshot (1920x1080 client). Local only.
Ranks: template match against glyphs in templates/ (learned), fallback Windows OCR.
Suits: colour of the centre icon: gold=M moon, red=R rose, blue=S snow, green=F feather."""
import os, sys, json
import numpy as np, cv2
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
TPL = os.path.join(HERE, 'templates'); os.makedirs(TPL, exist_ok=True)
CW = 110  # card width px
GLYPH, GLYPH_FRAME = (40, 36), (1080, 1920)  # rank glyph h, w (every template's size); frame h, w
RANKS = 'A23456789TJQK'  # templates() stops unless every rank has a usable template

def imwrite(path, img):
    """cv2.imwrite fails silently on non-ASCII paths on Windows; encode then write bytes."""
    ok, buf = cv2.imencode(os.path.splitext(path)[1] or '.png', img)
    if ok: buf.tofile(path)
    return ok

def load(path):
    return np.asarray(Image.open(path).convert('RGB'))

LAST_N = [None]  # card count seen when no card was raised (raised cards can fool the width rule)
def cards(a, n_fix=None, band=None):
    """Return list of (left, top) for each hand card, left to right."""
    return _layout(_hand_band(a) if band is None else band, n_fix)

def _hand_band(a):
    # The card detector never reads pixels outside these rows.
    rgb = a[650:]  # body validation can extend below the search band
    return np.minimum(np.minimum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])

def _layout(g, n_fix=None):
    band = g[:350, 300:1700] > 215
    col = band.sum(0)
    xs = np.where(col > 60)[0]
    if len(xs) == 0: return []
    x0, x1 = xs.min() + 300, xs.max() + 300
    span = x1 - x0 + 1
    n = round(span / CW); pitch = CW
    if span - n * CW > 10:  # 9+ cards overlap: same width, last card full, others closer together
        n += 1
    if n_fix: n = n_fix
    if n > 1 and (span - n * CW < -10 or span - n * CW > 10): pitch = (span - CW) / (n - 1)  # n == 1 has no pitch
    out = []
    for i in range(n):
        l = int(round(x0 + i * pitch))
        out.append((int(l), card_top(g, l)))
    return out

def card_top(g, l):
    """Top edge = start of a mostly-bright stretch >=60px in the card's top margin columns."""
    cols = (g[:350, l + 52:l + 83] > 215).mean(1) > 0.8  # rows where top band is white
    run = 0
    for y, v in enumerate(cols):
        run = run + 1 if v else 0
        if run >= 4:  # top margin row band found; verify card body below is mostly bright
            y0 = y - 3
            if (g[y0:y0 + 150, l + 8:l + 100] > 200).mean() > 0.5: return 650 + y0
            run = 0
    return 808

def glyph(a, l, t):
    c = a[t + 6:t + 46, l + 6:l + 42]
    if c.shape[:2] != GLYPH: return np.zeros(c.shape[:2], np.uint8)  # cut off (cvtColor asserts on empty): callers check the shape
    g = cv2.cvtColor(c, cv2.COLOR_RGB2GRAY)
    return (g < 110).astype(np.uint8) * 255

def suit(a, l, t):
    reg = a[t + 50:t + 135, l + 12:l + 98]
    hsv = cv2.cvtColor(reg, cv2.COLOR_RGB2HSV)
    m = (hsv[..., 1] > 90) & (hsv[..., 2] > 60)
    if m.sum() < 40: return '?', 0
    h = hsv[..., 0][m].astype(int)  # 0..179
    votes = dict(R=((h < 8) | (h > 165)).sum(), M=((h >= 12) & (h <= 32)).sum(),
                 F=((h >= 40) & (h <= 90)).sum(), S=((h >= 95) & (h <= 130)).sum())
    k = max(votes, key=votes.get)
    return k, round(votes[k] / max(1, m.sum()), 2)

def templates():
    out = {}
    for f in os.listdir(TPL):
        if f.endswith('.png'):
            # cv2.imread returns None for non-ASCII paths on Windows (e.g. a folder named 桌面),
            # which later fails matchTemplate with (-215) !_templ.empty(); decode from bytes instead.
            buf = np.fromfile(os.path.join(TPL, f), np.uint8)
            t = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE) if buf.size else None  # imdecode raises on 0 bytes
            # A one-colour template has no features and TM_CCOEFF_NORMED scores it 1.0 against anything.
            if t is not None and t.shape == GLYPH and t.min() < t.max(): out.setdefault(f.split('_')[0], []).append(t)
    # A missing rank is never reported as '?': its cards match the nearest other rank with high confidence.
    missing = [r for r in RANKS if r not in out]
    if missing: raise SystemExit(f'模板缺失：缺少点数 {" ".join(missing)} 的可用模板（{TPL}），请重新下载安装')
    return out

def rank(gl, tpls):
    """Returns (rank, confidence). Confidence is lifted to 0.85 when the winner is clearly ahead."""
    g = cv2.copyMakeBorder(gl, 4, 4, 4, 4, cv2.BORDER_CONSTANT)
    sc = {r: max(float(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED).max()) for t in lst) for r, lst in tpls.items()}
    if not sc: return '?', 0.0
    top = sorted(sc.items(), key=lambda kv: -kv[1])
    best, score = top[0]; second = top[1][1] if len(top) > 1 else 0
    if score >= 0.65 and score - second >= 0.15: score = max(score, 0.85)
    return best, round(score, 2)

def learn(a, labels):
    """labels like 'AM KM KS ...' -> save rank glyph templates."""
    for i, ((l, t), lab) in enumerate(zip(cards(a), labels.split())):
        r = lab[:-1].replace('10', 'T'); g = glyph(a, l, t)
        if g.shape != GLYPH: continue  # cut off at the frame edge: would never match anything
        imwrite(os.path.join(TPL, f'{r}_{len(os.listdir(TPL))}.png'), g)

def _check_raised(a, band, layout, at):
    """Reject false tops on bright scenery only when the normal row is unambiguous."""
    if len(layout) < 5:
        return layout
    base = max(t for _, t in layout)
    if all(base - t <= 15 for _, t in layout):
        return layout
    row = sorted(t for _, t in layout)[len(layout) // 2]
    if base - row > 3 or sum(abs(t - row) <= 3 for _, t in layout) * 2 <= len(layout):
        return layout

    def white_top(l, t):
        y = t - 650
        return (band[y:y+40, l+8:l+83] > 200).mean()

    checked = []
    for l, t in layout:
        # A real raised card still has a white top and a readable corner.
        if (row - t > 15 and at(l, t)[1] < .8 and white_top(l, t) < .5
                and white_top(l, row) >= .7 and at(l, row)[1] >= .8
                and suit(a, l, row)[1] >= .6):
            t = row
        checked.append((l, t))
    return checked


def read_hand(a):
    """[] for a frame that can't be read (wrong size, card cut off): the caller grabs a new one."""
    tpls = templates(); res = []
    if a.shape[:2] != GLYPH_FRAME: return []
    band = _hand_band(a)
    cs = cards(a, band=band)
    ranks = {}
    def at(l, t):
        if (l, t) not in ranks:
            g = glyph(a, l, t)
            ranks[l, t] = rank(g, tpls) if g.shape == GLYPH else ('?', 0)
        return ranks[l, t]
    # 9 张及以上手牌共用同一托盘宽度，按点数模板平均匹配度择优确定张数（支持 11~12 张手牌）
    if len(cs) == 9:
        # Compare all interiors even during a deal, when only a few
        # corners may be visible. Shared positions use cached scores.
        def quality(layout):
            return sum(at(*pos)[1] for pos in layout) / len(layout)
        best_q = quality(cs)
        for cand_n in (10, 11, 12):
            cand = _layout(band, cand_n)
            q = quality(cand)
            if q > best_q:
                cs, best_q = cand, q
    cs = _check_raised(a, band, cs, at)
    base = max(t for l, t in cs) if cs else 0
    raised = any(base - t > 15 for l, t in cs)
    if not raised: LAST_N[0] = len(cs)
    elif LAST_N[0] and LAST_N[0] != len(cs):
        cs = _check_raised(a, band, _layout(band, LAST_N[0]), at)
        base = max(t for l, t in cs)
    for l, t in cs:
        r, rs = at(l, t)
        if r == "?": return []
        s, ss = suit(a, l, t)
        res.append(dict(card=r + s, rank_conf=rs, suit_conf=ss, x=l + CW // 2, y=t + 90,
                        selected=bool(base - t > 15)))
    return res

def checked_selection(a, current, before, *, tpls=None):
    """Verify vertical movement against the confirmed hand, never the desired move.

    Return None on an ambiguous frame. The caller must then rescan without clicking.
    """
    if not before or len(current) != len(before) or a.shape[:2] != GLYPH_FRAME:
        return None
    if tpls is None:
        tpls = templates()
    selected = set()
    for i, (old, now) in enumerate(zip(before, current), 1):
        if old['selected'] or abs(old['x'] - now['x']) > 12:
            return None
        normal = old['y'] - 90
        top = now['y'] - 90
        expected = old['card']
        left = now['x'] - CW // 2
        old_left = old['x'] - CW // 2

        def matches(y):
            # 抬起放大（约 1.14x）会使单牌左右各外扩约 8px，连抬时左上角可偏离 old_left 达 12px
            xs = (old_left, left, old_left - 5, old_left + 5, old_left - 9, old_left + 9, old_left - 12, old_left + 12)
            for x in dict.fromkeys(xs):
                if x == left and y == top and abs(left - old_left) <= 2:
                    r, score = now['card'][0], now['rank_conf']
                else:
                    g = glyph(a, x, y)
                    if g.shape != GLYPH:
                        continue
                    r, score = rank(g, tpls)
                if (score < .8 or r != expected[0]) and y < normal - 15:
                    # Raised cards are about 1.14x larger in the 1080p capture.
                    corner = a[y:y+55, x:x+52]
                    if corner.shape[:2] == (55, 52):
                        g = glyph(cv2.resize(corner, (46, 48)), 0, 0)
                        r, score = rank(g, tpls)
                if score >= .8 and r == expected[0]:
                    # Overlap can obscure the suit. A clear contradiction is unsafe.
                    if y == top and abs(left - old_left) <= 2:
                        s, confidence = now['card'][-1], now['suit_conf']
                    else:
                        s, confidence = suit(a, old_left, y)
                    return confidence < .6 or s == expected[1]
            return False

        if abs(normal - top) <= 15:
            if not matches(top):
                return None
            continue
        if top > normal:
            return None
        up, down = matches(top), matches(normal)
        if up == down:
            return None
        if up:
            selected.add(i)
    return selected


if __name__ == '__main__':
    a = load(sys.argv[1])
    if len(sys.argv) > 2 and sys.argv[2] == 'learn': learn(a, sys.argv[3])
    for c in read_hand(a): print(json.dumps(c))
