"""Auto-progress: wraps pilot.py (which plays one run) with the menu flow between runs.
- win  : 结算 (never 红藤尽头) -> continue -> 跳过 (never claim) -> 退出 -> next difficulty -> 开始竞秘
- loss : 重新挑战 straight away (never claim)
- 行程不足/补充 popup: always 取消
- character fully cleared (已通关 3/3): stop and save char_done.png (arrow not verified yet)
Stops on F8, 5 losses in a row, or 6 consecutive errors. Log: auto.log"""
import ctypes, json, re, sys, time
import os
from pathlib import Path
root = Path(__file__).resolve().parent; sys.path.insert(0, str(root))
import act, look, advise, pilot, capture

log = pilot.log
def text(ls): return '|'.join(l['t'].replace(' ', '') for l in ls)
def btn(ls, name): return next((l for l in ls if l['t'].replace(' ', '') == name), None)
MOVES = 0
def click(x, y, wait=4):
    global MOVES
    act.act('click', x, y); MOVES += 1; time.sleep(wait * 0.55)  # the loop re-reads the page anyway
def nap(s):  # a watchdog kick during a pause must not kill the run
    try: time.sleep(s)
    except KeyboardInterrupt: pass
IS_LINUX = sys.platform.startswith("linux")
def f8():
    if (root / "card.stop").exists():
        return True
    if IS_LINUX:
        return False
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x77) & 0x8001)

def stamina(ls):
    for item in ls:
        if item['cx']<1480 or item['cy']>130:continue
        match=re.search(r'(?<!\d)(\d{1,3})[/／]300(?!\d)',item['t'].replace(' ',''))
        if match and int(match[1])<=300:return int(match[1])
    return None

def new_run():
    old = advise.load_state()
    st = dict(levels={}, knowers=[], seals=[], last_discards=3, max_disc=old.get('max_disc', 3),
              max_plays=old.get('max_plays', 3), slots=old.get('slots', 6), targets=old.get('targets', {}))
    cf = root / 'character.json'
    if cf.exists(): st.update(json.load(open(cf, encoding='utf-8')))  # e.g. no_face for a deck without J/Q/K
    pilot.save(st)

# fixed button centres (game client px), measured from screenshots: OCR only decides WHICH page, never where to click
FIX = {'挑战': (1680, 950), '开始竞秘': (1666, 986), '右箭头': (1844, 530), '结算': (699, 969), '跳过': (706, 989),
       '取消': (788, 763), '继续': (960, 900)}

def watchdog():
    """If auto.log is silent for 45 s, dump every thread's stack to hang_trace.txt and kick the main loop."""
    import threading, faulthandler, _thread, os
    lf = root / 'auto.log'
    def loop():
        while True:
            time.sleep(5)
            try: quiet = time.time() - os.path.getmtime(lf)
            except OSError: continue
            if quiet > 45:
                with open(root / 'hang_trace.txt', 'a', encoding='utf-8') as f:
                    f.write(time.strftime('\n== %H:%M:%S quiet %ds ==\n') % quiet); f.flush(); faulthandler.dump_traceback(f)
                log('卡住超过45秒，已记录位置，自动重来'); _thread.interrupt_main()
    threading.Thread(target=loop, daemon=True).start()

def main():
    pilot.ENHANCED = '--enhanced' in sys.argv and '--classic' not in sys.argv
    pilot.VERIFY_SELECTION = '--skip-selection-check' not in sys.argv
    if not pilot.VERIFY_SELECTION:
        log('选牌后校验已关闭，漏点可能导致出错牌')
    if IS_LINUX:
        import fcntl
        lock_file = open(root / 'campaign.lock', 'a+')
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lock_file.close()
            return log('STOP 无法独占竞秘任务')
        pid = root / 'campaign.pid'
        try:
            (root / 'card.stop').unlink(missing_ok=True)
            pid.write_text(str(os.getpid()))
            _main()
        finally:
            pid.unlink(missing_ok=True)
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            finally:
                lock_file.close()
        return
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(None, False, r'Local\SilverPalaceCampaign')
    if not mutex or kernel.GetLastError() == 183:
        if mutex: kernel.CloseHandle(ctypes.c_void_p(mutex))
        return log('STOP 无法独占竞秘任务')
    pid = root / 'campaign.pid'
    try:
        (root / 'card.stop').unlink(missing_ok=True)
        pid.write_text(str(os.getpid()))
        _main()
    finally:
        pid.unlink(missing_ok=True)
        kernel.CloseHandle(ctypes.c_void_p(mutex))

def _main():
    losses = errors = 0; last = None
    stuck = transient = kicks = 0; mark = seen = None; moved = time.monotonic()  # loops that click nothing: stop instead of retrying forever
    tried=False
    one='--one' in sys.argv
    log('自动推关开始（F8 停止）'); watchdog()
    while True:
        if f8(): return log('F8 停止')
        if MOVES + pilot.CLICKS != mark: mark = MOVES + pilot.CLICKS; transient = kicks = 0; moved = time.monotonic()
        try:
            ls = look.look()[0]; t = text(ls)  # background capture: no need to pull the game forward
            if any(word in t for word in ('补充','行程不足','购买铁币','铁币不足')) or (tried and '购买' in t):
                cancel=btn(ls,'取消')
                if not cancel:return log('STOP 未识别取消，不购买')
                tried=True
                click(cancel['cx'],cancel['cy'],2);log('取消补充，不购买');continue
            if '红藤尽头' in t and btn(ls, '结算'):
                log('通关，点结算'); last = 'win'; losses = 0; click(*FIX['结算'], 5); continue
            if ('点击空白处继续' in t or '点击任意处继续' in t) and '回合' not in t:
                click(*FIX['继续'], 3); continue
            if '领取奖励' in t:
                reward=btn(ls,'领取奖励')
                retry=btn(ls,'重新挑战')
                # 兼容通关结算页的“跳过”与“跳过并退出”按钮文案
                skip=btn(ls,'跳过') or btn(ls,'跳过并退出')
                if not reward or not (retry or skip):return log('STOP 结算按钮未确认')
                lost='失败' in t or bool(retry and not skip and last!='win')
                if lost:last='loss'
                energy=stamina(ls)
                if '--rewards' in sys.argv and not tried and (energy is None or energy>=5):
                    tried=True
                    log('尝试领取奖励，行程',energy)
                    click(reward['cx'],reward['cy'],5);continue
                if one and lost:return log('单局结束，失败')
                if lost:
                    losses+=1
                    if losses>=5:return log('STOP 连续失败',losses)
                    if not retry:return log('STOP 未识别重新挑战')
                    new_run();tried=False
                    log('失败，重新挑战');click(retry['cx'],retry['cy'],5);continue
                if not skip:return log('STOP 未识别跳过，保留结算页')
                log('跳过领奖');click(skip['cx'],skip['cy'],4)
                if one:return log('单局结束')
                continue
            if btn(ls, '重新挑战') and btn(ls, '退出'):  # after claim/skip
                if one:return log('单局结束')
                tried=False
                name = '重新挑战' if last == 'loss' else '退出'
                if last == 'loss': new_run()
                log('点', name); click(btn(ls,name)['cx'], btn(ls,name)['cy'], 5); continue
            if '开始竞秘' in t:
                tried=False;last=None
                new_run(); log('开新局', re.search(r'难度\S{0,4}', t)[0] if re.search(r'难度\S{0,4}', t) else ''); click(*FIX['开始竞秘'], 6); continue
            if btn(ls, '挑战'):  # character page (OCR often garbles 已通关 into 已通）)
                # 01 红蔷薇为 8/8，其余角色为 3/3
                if re.search(r'已通.?(?:3[/／]3|8[/／]8)', t):  # character done: right arrow (1844,530) -> next character
                    for hop in range(8):  # skip every character that is already 3/3; stop at a locked one
                        click(*FIX['右箭头'], 3); ls2 = t2 = None
                        for _ in range(3):  # the slide animation can take a moment
                            ls2 = look.look()[0]; t2 = text(ls2)
                            if btn(ls2, '挑战') or re.search('未解锁|解锁条件', t2): break
                            time.sleep(1.5)
                        if re.search('未解锁|解锁条件', t2): return log('STOP 下一个角色未解锁，全部角色已打完')
                        if btn(ls2, '挑战') and not re.search(r'已通.?(?:3[/／]3|8[/／]8)', t2): break
                    else:
                        from PIL import Image, ImageDraw; im = Image.open(look.SHOT).convert('RGB'); ImageDraw.Draw(im).rectangle((0, im.height - 45, 420, im.height), fill=0); im.save(root / 'char_done.png')
                        return log('STOP 切换下一个角色失败（看 char_done.png）')
                    log('角色全通，切到下一个角色', t2[:80]); continue
                json.dump(dict(no_face='没有人物' in t), open(root / 'character.json', 'w', encoding='utf-8'))  # character rules for the shop
                log('点挑战'); click(*FIX['挑战'], 5); continue
            before = MOVES + pilot.CLICKS
            if before != seen: stuck = 0  # something was clicked since the last idle pass
            pilot.run()  # in-game: plays until a menu page (or an error)
            errors = 0
            seen = MOVES + pilot.CLICKS
            stuck = stuck + 1 if seen == before else 0
            if stuck >= 5 and time.monotonic() - moved > 90: return log('STOP 页面一直没有进展（游戏语言需为简体中文、分辨率 1920×1080），最后：', pilot.LAST[:120])
        except SystemExit as e:
            if any(k in str(e) for k in ('鼠标', '前台', '失焦')):  # user moved the mouse / focus fight: transient
                transient += 1
                if transient >= 120: return log('STOP 游戏一直无法切到前台或鼠标被占用：', str(e)[:60])
                if transient in (1, 20, 60): log('等一下再点', str(e)[:60])
                try: os.utime(root / 'auto.log')  # waiting, not hung: keeps the 45 s watchdog quiet
                except OSError: pass
                nap(1.5); continue
            if str(e).startswith((capture.SIZE_ERR, '模板缺失')): return log('STOP', e)  # retrying can't fix these
            errors += 1; log('出错，重试', errors, e)
            if str(e) == 'F8' or errors >= 6: return log('STOP', e)
            nap(2)
        except KeyboardInterrupt:  # from the watchdog: start the page loop over
            kicks += 1
            if kicks >= 4: return log('STOP 多次卡住没有进展（看 hang_trace.txt）')
            nap(1); continue
        except Exception as e:
            import traceback; errors += 1; log('异常，重试', errors, repr(e)[:200], traceback.format_exc()[-600:].replace(chr(10), ' / '))
            if errors >= 6: return log('STOP 异常过多')
            nap(2)

if __name__ == '__main__': main()
