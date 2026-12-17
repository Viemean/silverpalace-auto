"""One-shot game commands (compact output, no images):
  game.py look            -> status + hand + top plays
  game.py play 2 3 4 5    -> select cards (1-based) and click 出牌
  game.py discard 1 6     -> select cards and click 弃牌
  game.py click X Y       -> click client px, then print OCR text
  game.py text            -> OCR lines only
  game.py learn I R       -> save card I's rank glyph as rank R (from last look)
  game.py glyphs          -> save unknown-rank glyph strip to %TEMP%/sp_glyphs.png"""
import json, os, re, sys, time, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import capture, look, recog, advise
from act import act
import cv2, numpy as np
SHOT = os.path.join(tempfile.gettempdir(), 'sp_full.png')
PLAY_BTN, DISC_BTN = (1227, 692), (692, 692)

def status(lines):
    t = ' | '.join(l['t'] for l in lines); s = {}
    for k, pat in [('round', r'回合\s*(\d+)\s*/\s*(\d+)'), ('opp', r'对方\W*(\d+)'), ('me', r'我方\W*(\d+)'),
                   ('plays', r'出牌\W*(\d+)'), ('discards', r'弃牌\W*(\d+)'), ('deck', r'(\d+)\s*/\s*52')]:
        m = re.search(pat, t)
        if m: s[k] = '/'.join(m.groups())
    if 'me' not in s:  # 我方 number is often a separate OCR line to the right of 我方：
        anchor = next((l for l in lines if '方' in l['t'] and l['cx'] < 1700 and l['cy'] < 200), None)
        if anchor:
            nums = [l for l in lines if re.fullmatch(r'[\d,，]+', l['t'].replace(' ', ''))
                    and abs(l['cy'] - anchor['cy']) < 20 and 0 < l['cx'] - anchor['cx'] < 200]
            if nums: s['me'] = re.sub(r'\D', '', nums[0]['t'])
    return s, t

def hand(stable=True):
    prev = None
    for _ in range(8):
        capture.grab(SHOT); a = recog.load(SHOT); h = recog.read_hand(a)
        sig = [(c['x'], c['card']) for c in h]
        if not stable or (sig == prev and h): return a, h
        prev = sig; time.sleep(0.6)
    return a, h

def cmd_look():
    a, h = hand()
    lines, _ = look.look()
    s, _ = status(lines)
    st = advise.load_state()
    print('状态', json.dumps(s, ensure_ascii=False), '知情者', [k['name'] for k in st['knowers']])
    bad = [i + 1 for i, c in enumerate(h) if c['rank_conf'] < 0.85 or c['suit_conf'] < 0.6]
    print('手牌', ' '.join(f"{i+1}:{c['card']}" for i, c in enumerate(h)), '| 不确定:', bad or '无')
    if h and not bad:
        for r in advise.solve(' '.join(c['card'] for c in h), st)[:3]:
            print('建议', r['位置'], r['牌型'], f"{r['传闻']}x{r['可信度']}={r['分数']}")
    json.dump(h, open(os.path.join(tempfile.gettempdir(), 'sp_hand.json'), 'w'))

def select(idx, before=None):
    """Wait for a stable selection before toggling again, including after the final click."""
    desired=set(idx)
    tpls = recog.templates() if before is not None else None

    def scan():
        frame, cards = hand(stable=False)
        if before is not None:
            return cards, recog.checked_selection(frame, cards, before, tpls=tpls)
        return cards, {i+1 for i,c in enumerate(cards) if c['selected']}

    got = None
    for attempt in range(4):
        time.sleep(.36)
        h, got = scan()
        if got is None:
            continue
        if attempt or got:
            time.sleep(.22)
            other, confirmed = scan()
            if len(other)!=len(h) or confirmed!=got:
                got = None
                continue
        if got==desired:return
        if attempt==3 or not desired.issubset(range(1,len(h)+1)):break
        for i in sorted(got ^ desired):
            c=h[i-1]
            if before is not None and i not in got:
                # A false top may place the observed click point above the card.
                c=before[i-1]
            act('click',c['x'],c['y']-(60 if i in got else 0))
            time.sleep(.13)
    if got is None: raise SystemExit('选牌后牌面或位置无法确认，未出牌')
    raise SystemExit(f'选中不符: 想要 {sorted(idx)} 实际 {sorted(got)}，未出牌')

def cmd_go(btn, idx, wait):
    select(idx); act('click', *btn); time.sleep(wait)
    lines, _ = look.look(); s, t = status(lines)
    print('结果', json.dumps(s, ensure_ascii=False)); print('文字', t[:300])

def _font(size):
    from PIL import ImageFont
    for name in (
        'arial.ttf',
        '/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/TTF/DejaVuSans.ttf',
    ):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def read_num(box, grab=True):
    """OCR a number inside box (client px) of the last/new shot; padded with a word for context."""
    from PIL import Image, ImageDraw
    if grab: capture.grab(SHOT)
    p = os.path.join(tempfile.gettempdir(), 'sp_num.png')
    raw = Image.open(SHOT).crop(box); raw.save(p)  # OCR reads the bare crop best; padding with 'Gold' adds stray digits
    d = re.sub(r'\D', '', ' '.join(l['t'] for l in look.ocr(p, 'en-US')))
    if d: return int(d)
    im = raw.convert('L')
    im = im.point(lambda v: 0 if v > 150 else 255); im = im.resize((im.width * 2, im.height * 2))
    cv = Image.new('L', (im.width + 340, max(160, im.height + 40)), 255); cv.paste(im, (320, 20))
    ImageDraw.Draw(cv).text((20, 50), 'Gold', fill=0, font=_font(56)); cv.save(p)
    d = re.sub(r'\D', '', ' '.join(l['t'] for l in look.ocr(p, 'en-US')))
    return int(d) if d else None

def money():
    from PIL import Image
    capture.grab(SHOT); p = os.path.join(tempfile.gettempdir(), 'sp_money.png')
    src = Image.open(SHOT).crop((330, 38, 430, 92)); src.save(p)
    d = re.sub(r'\D', '', ' '.join(l['t'] for l in look.ocr(p, 'en-US')))
    if d: return int(d)
    src = src.convert('L')
    from PIL import ImageDraw, ImageOps
    variants = [(150, 2), (100, 2), (190, 1.5), (None, 2)]  # one digit style can defeat a single preprocessing: try several
    for th, sc in variants:
        im = ImageOps.invert(src) if th is None else src.point(lambda v, th=th: 0 if v > th else 255)
        im = im.resize((int(100 * sc), int(54 * sc)), Image.LANCZOS)
        cv = Image.new('L', (700, 200), 255); cv.paste(im, (320, (200 - im.height) // 2))  # OCR needs context text
        ImageDraw.Draw(cv).text((20, 60), 'Gold', fill=0, font=_font(56)); cv.save(p)
        d = re.sub(r'\D', '', ' '.join(l['t'] for l in look.ocr(p, 'en-US')))
        if d: return int(d)
    return read_num((342,38,420,88),False)

def cmd_glyphs():
    a = recog.load(SHOT)
    g = [recog.glyph(a, l, t) for l, t in recog.cards(a)]
    recog.imwrite(os.path.join(tempfile.gettempdir(), 'sp_glyphs.png'),
                cv2.resize(np.hstack([cv2.copyMakeBorder(x, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=128) for x in g]), None, fx=1.5, fy=1.5))
    print(os.path.join(tempfile.gettempdir(), 'sp_glyphs.png'))

if __name__ == '__main__':
    c, *a = sys.argv[1:] or ['look']
    if c == 'look': cmd_look()
    elif c == 'play': cmd_go(PLAY_BTN, list(map(int, a)), 9)
    elif c == 'discard': cmd_go(DISC_BTN, list(map(int, a)), 4)
    elif c == 'click':
        act('click', int(a[0]), int(a[1])); time.sleep(float(a[2]) if len(a) > 2 else 3)
        print(' | '.join(f"{l['t']}@{l['cx']},{l['cy']}" for l in look.look()[0]))
    elif c == 'text': print(' | '.join(f"{l['t']}@{l['cx']},{l['cy']}" for l in look.look()[0]))
    elif c == 'glyphs': cmd_glyphs()
    elif c == 'next':  # shop -> next round, dismiss banner, read hand
        act('click', 1203, 967); time.sleep(6); act('click', 960, 300); time.sleep(3); cmd_look()
    elif c == 'win':  # dismiss win screen -> shop text + money
        act('click', 960, 250); time.sleep(4)
        print(' | '.join(f"{l['t']}@{l['cx']},{l['cy']}" for l in look.look()[0]))
        print('线索', money())
    elif c == 'money': print('线索', money())
    elif c == 'learn':
        a_ = recog.load(SHOT); l, t = recog.cards(a_)[int(a[0]) - 1]
        recog.imwrite(os.path.join(recog.TPL, f"{a[1]}_{len(os.listdir(recog.TPL))}.png"), recog.glyph(a_, l, t)); print('ok')

