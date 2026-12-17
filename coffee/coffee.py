"""SilverPalace 咖啡工坊，适用中文 16:9 界面。F8 停止。"""

import ctypes as c
import json, re, socket, sys, time, os
from pathlib import Path
import cv2, numpy as np

IS_LINUX = sys.platform.startswith("linux")
ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
if not IS_LINUX:
    from ctypes import wintypes as w
    from PIL import ImageGrab
    u = c.windll.user32
    u.SetProcessDPIAware()
else:
    w = None
    u = None
cv2.setNumThreads(2)
with np.load("ui.npz", allow_pickle=False) as data:
    UI = dict(data)


def _linux_cmd(cmd):
    with socket.create_connection(("127.0.0.1", 47321), timeout=5) as s:
        s.sendall(json.dumps(cmd).encode())
        if cmd.get("op") in ("frame", "raw_frame"):
            chunks = []
            while True:
                buf = s.recv(262144)
                if not buf:
                    break
                chunks.append(buf)
            return b"".join(chunks)
        return json.loads(s.recv(65536).decode())


def log(*args):
    msg = re.sub(r"(?i)UID\s*[:：]?\s*\d+", "UID:****", " ".join(map(str, args)))  # never log the account UID
    try:
        print(msg, flush=True)
    except (UnicodeError, OSError, ValueError):  # console code page (e.g. cp950) may lack a character
        pass
    with open("coffee.log", "a", encoding="utf8") as f:
        print(time.strftime("%H:%M:%S"), msg, file=f)


STOP = ROOT / "stop.flag"      # the GUI creates this file to stop the script
RUNNING = ROOT / "running.flag"  # exists while the script runs, so the GUI can show its state


def _key(vk, scan, down):
    if IS_LINUX:
        name = {32: "space", 0x1B: "esc"}.get(vk)
        if name is None:
            raise SystemExit(f"不支持的按键：{vk}")
        r = _linux_cmd({"op": "key", "key": name, "down": bool(down)})
        if not r.get("ok"):
            raise SystemExit(f"按键失败：{r.get('err', r)}")
        return
    u.keybd_event(vk, scan, 0 if down else 2, 0)


def check_stop():
    if STOP.exists():
        raise SystemExit("已停止（界面上点了停止）")
    if IS_LINUX:
        return
    if u.GetAsyncKeyState(0x77) & 0x8001:
        raise SystemExit("已停止，按下 F8")


def check():
    check_stop()
    if IS_LINUX:
        return
    if u.GetForegroundWindow() != h or u.IsIconic(h):
        raise SystemExit("已停止，游戏失去焦点")


def screen():
    check()
    if IS_LINUX:
        data = _linux_cmd({"op": "raw_frame"})
        if not data.startswith(b"RAW1") or len(data) < 12:
            raise SystemExit("无法获取游戏画面，请确认 clicker.py 与游戏均已启动")
        w_px = int.from_bytes(data[4:8], "little")
        h_px = int.from_bytes(data[8:12], "little")
        rgb = np.frombuffer(data, dtype=np.uint8, offset=12).reshape((h_px, w_px, 3))
        arr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        check()
        return arr if (w_px, h_px) == (1920, 1080) else cv2.resize(arr, (1920, 1080))
    p = w.POINT()
    u.ClientToScreen(h, c.byref(p))
    x, y = p.x, p.y
    r = w.RECT()
    u.GetClientRect(h, c.byref(r))
    W, H = r.right, r.bottom
    if abs(W / H - 16 / 9) > 0.01:
        raise SystemExit("请使用 16:9 游戏窗口")
    a = np.asarray(ImageGrab.grab((x, y, x + W, y + H), all_screens=True))
    check()
    return cv2.resize(cv2.cvtColor(a, cv2.COLOR_RGB2BGR), (1920, 1080))


def click(x, y):
    check()
    if IS_LINUX:
        r = _linux_cmd({"op": "click", "x": int(round(x)), "y": int(round(y))})
        if not r.get("ok"):
            raise SystemExit(f"点击失败：{r.get('err', r)}")
        time.sleep(0.08)
        return
    r = w.RECT()
    u.GetClientRect(h, c.byref(r))
    p = w.POINT(round(x * r.right / 1920), round(y * r.bottom / 1080))
    u.ClientToScreen(h, c.byref(p))
    u.SetCursorPos(p.x, p.y)
    time.sleep(0.065)
    q = w.POINT()
    u.GetCursorPos(c.byref(q))
    check()
    if abs(p.x - q.x) > 5 or abs(p.y - q.y) > 5 or u.WindowFromPoint(q) != h:
        raise SystemExit("鼠标移动或窗口被遮挡，已停止")
    u.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.045)
    u.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.08)


def match(a, k):
    x, y = UI[k + "xy"]
    t = UI[k]
    H, W = t.shape[:2]
    return cv2.matchTemplate(a[y - 5 : y + H + 5, x - 10 : x + W + 10], t, 5).max()


def levels(a):
    out = []
    for i in range(7):
        y = round(270 + 106.67 * i)
        if a[y - 38 : y + 6, 280:337].mean() < 155:
            break
        out.append(
            int(
                sum(
                    (a[y - 12 : y + 12, x - 13 : x + 13, 1] < 100).sum() > 90
                    for x in (97, 132, 168)
                )
            )
        )
    return out


def tile(j):
    return 1505 + 145 * (j % 3), 268 + 226 * (j // 3)


def scores(a, step):
    # 订单图标是当前选项的缩小版，按位置逐个对比，防止把相似颜色当成同一种材料。
    result = []
    for j in range(6 + step):
        x, y = tile(j)
        t = cv2.resize(
            a[y - 53 : y + 53, x - 51 : x + 51], (77, 80), interpolation=cv2.INTER_AREA
        )[5:-5, 5:-5]
        r = cv2.matchTemplate(a[210:330, 146:567], t, 5)
        result.append(
            [
                round(float(r[:, max(0, i * 101 + 2) : i * 101 + 40].max()), 3)
                for i in range(4)
            ]
        )
    return np.array(result).T


def order(a, step):
    s = scores(a, step)
    if not step:
        j = s[0, :3].argmax()
        if s[0, j] < 0.69:
            return None
        items = [int(j)]
        v = s[1:, 3:]
        k = np.unravel_index(v.argmax(), v.shape)
        if v[k] > 0.71:
            items.append(int(k[1] + 3))
        return items
    items = []
    for row in s[1:]:
        j = int(row.argmax())
        if row[j] > 0.71:
            items.append(j)
    return items


def selected(a, step):
    out = []
    for j in range(6 + step):
        x, y = tile(j)
        x += 44
        y -= 43
        if (a[y - 8 : y + 8, x - 8 : x + 8, 1] > 145).sum() > 30:
            out.append(j)
    return out


def save(a, name="state"):
    cv2.imwrite(name + ".jpg", cv2.resize(a, (960, 540)))


def heat(a):
    # 找到精确火候文字位置，提前约一帧释放空格。
    r = cv2.matchTemplate(a[275:805, 1320:1460], UI["mark"], 5)
    _, val, _, loc = cv2.minMaxLoc(r)
    if val < 0.62:
        return
    goal = 289 + loc[1]
    start = time.monotonic()
    check()
    _key(32, 57, True)
    try:
        while time.monotonic() - start < 2.8:
            a = screen()
            dt = time.monotonic() - start

            if (a[goal + 18 : goal + 27, 1268:1288, 2] > 140).mean() > 0.55:
                break
    finally:
        _key(32, 57, False)
    log("控制火候", goal, round(dt, 2))
    time.sleep(0.32)
    b = screen()
    line = np.where((b[280:795, 1270:1286, 1] > 135).mean(axis=1) > 0.65)[0]
    if len(line):
        log("火候偏差", int(line[0]) + 280 - goal)
    time.sleep(1.53)


def foam(a):
    # 跟踪金色区域和箭头，结合移动速度补偿按键延迟。
    start = time.monotonic()
    prev = None
    while time.monotonic() - start < 4 and match(a, "foam") > 0.56:
        bar = a[280:790, 1280:1291]
        bright = (
            (bar[:, :, 2].mean(1) > 206)
            & (bar[:, :, 1].mean(1) > 155)
            & (bar[:, :, 0].mean(1) < 195)
        )
        pos = np.where(bright)[0]
        m = cv2.matchTemplate(a[240:830, 1205:1270], UI["arrow"], 5)
        _, v, _, loc = cv2.minMaxLoc(m)
        if 20 < len(pos) < 100 and v > 0.51:
            y = loc[1] + 266
            goal = 280 + np.median(pos)
            speed = 0 if prev is None else np.clip(y - prev, -26, 26)
            prev = y
            if abs(y + speed * 0.8 - goal) < 18:
                check()
                _key(32, 57, True)
                time.sleep(0.055)
                _key(32, 57, False)
                log("牛奶打发", y, goal)
                time.sleep(0.82)
                return
        a = screen()


def run():
    global h
    if IS_LINUX:
        try:
            st = _linux_cmd({"op": "ping"})
        except OSError as e:
            raise SystemExit(f"点击助手 clicker.py 未运行：{e}")
        if not st.get("vk") or not st.get("ei"):
            raise SystemExit("未检测到游戏画面或输入通道")
        h = 1
    else:
        h = 0
        for title in ("SilverPalace  ", "SilverPalace"):
            k = 0
            while not h:
                k = u.FindWindowExW(None, k, None, title)
                if not k:
                    break
                cls = c.create_unicode_buffer(64)
                u.GetClassNameW(k, cls, 64)
                if cls.value not in ("CabinetWClass", "ExploreWClass"):
                    h = k
        if not h:
            raise SystemExit("没有找到 SilverPalace 窗口")
        if u.IsIconic(h):
            u.ShowWindow(h, 9)
        u.SetForegroundWindow(h)
        for i in range(60):
            check_stop()
            if u.GetForegroundWindow() == h:
                break
            if i == 4:
                log("等待游戏窗口到前台，可以点一下游戏窗口")
            u.keybd_event(0x12, 0, 0, 0)
            u.SetForegroundWindow(h)
            u.keybd_event(0x12, 0, 2, 0)
            time.sleep(0.25)
        time.sleep(0.8)
    log("开始，F8 停止")
    peak = sys.argv[1:2] == ["peak"]
    # 速刷：反复打日常营业最后一关「理论与实践」，做完前 5 杯就退出经营，拿 1 星领奖（每局 20 体力）
    fast = sys.argv[1:] == ["fast"]
    FAST_CUPS, FAST_LEVEL = 5, 6
    cups = 0  # 本局已做完的杯数
    quitting = False  # 速刷：5 杯已做完，正在退出经营
    quits, quit_at = 0, 0.0
    ending = False  # 速刷：已确认结束经营，等结算页
    fast_runs = 0
    target = None
    last = time.monotonic()
    claimed = set()
    reset = 0
    stage = "menu"
    retries = 0
    clicks = 0
    planned = {}
    if len(sys.argv) == 2 and sys.argv[1].isdigit() and 1 <= int(sys.argv[1]) <= 7:
        target = int(sys.argv[1]) - 1
        stage = "play"
    rounds = 0  # 峰值营业：已开局数
    claims = 0  # 循环模式：确认领奖次数
    finished = 0  # 峰值营业：出现「营业完成」的局数
    fails = 0  # 峰值营业：连续失败局数
    started = claim_at = 0.0
    ops = 0
    while True:
        ops += 1
        if ops > 3500:  # 每局重新计数，峰值营业可以一直循环
            raise SystemExit("操作已达上限")
        time.sleep(0.055)
        a = screen()
        if time.monotonic() - last > 28:
            save(a, "peak_state" if peak else "state")
            raise SystemExit(
                f"等待界面超时，已停止（峰值营业已完成 {finished} 局，领奖 {claims} 次）" if peak else "等待界面超时，已停止"
            )
        if match(a, "refill") > 0.8:
            # 「空闲行程补充」：体力不够了。只点取消，绝不补充
            time.sleep(0.4)
            a = screen()
            if match(a, "refill") > 0.8:
                save(a, "peak_state" if peak else "state")
                click(788, 763)
                summary = f"峰值营业完成 {finished} 局，" if peak else ""
                if fast or peak:
                    summary += f"共领奖 {claims} 次"
                raise SystemExit("体力不足（弹出空闲行程补充，已点取消），已停止。" + summary)
        if peak:
            on_menu = match(a, "peak") > 0.85 and match(a, "peakstart") > 0.85
            if match(a, "done") > 0.8 and match(a, "rating") > 0.8:
                # 「营业完成」：显示经营评分，点击空白处继续
                time.sleep(0.6)
                a = screen()
                if match(a, "done") < 0.8:
                    continue
                if stage != "after":
                    finished += 1
                    save(a, "peak_done")
                    log("营业完成，第", rounds, "局")
                click(960, 860)
                stage = "after"
                planned.clear()
                last = time.monotonic()
                time.sleep(1.5)
                continue
            if stage == "after" and on_menu:
                log("已回到峰值营业页面")
                stage = "menu"
                continue
            if stage == "after" and match(a, "daily") > 0.79:
                # 结算后游戏回到「日常营业」标签，切回峰值营业
                click(422, 124)
                last = time.monotonic()
                time.sleep(1.5)
                continue
            if stage == "menu":
                if not on_menu:
                    if not rounds and (match(a, "beans") > 0.78 or match(a, "mix") > 0.78):
                        rounds, stage, target = 1, "play", 7  # 从对局中间接着跑
                        started = last = time.monotonic()
                        continue
                    if not rounds and match(a, "claim3") > 0.75:
                        rounds, stage, target = 1, "after", 7  # 从领奖页接着跑
                        continue
                    if not rounds:
                        raise SystemExit("请打开峰值营业页面后再启动")
                    continue  # 刚退出结算，等回到峰值营业页面
                time.sleep(0.6)
                a = screen()
                if not (match(a, "peak") > 0.85 and match(a, "peakstart") > 0.85):
                    continue
                # 仅核对开局页截图特征，不能据此推断领奖页的宝箱单价。
                if match(a, "two") < 0.9:
                    save(a, "peak_state")
                    raise SystemExit(f"峰值营业开局界面与模板不符，已停止。共完成 {finished} 局，领奖 {claims} 次")
                rounds += 1
                log("峰值营业，第", rounds, "局")
                click(1645, 940)
                target = 7
                stage = "play"
                ops = 0
                started = last = time.monotonic()
                time.sleep(3)
                continue
            if on_menu and stage == "play":
                if time.monotonic() - started > 6:
                    save(a, "peak_state")
                    raise SystemExit(f"点了开始仍停在峰值营业页面，可能资源不足，已停止，共完成 {finished} 局，领奖 {claims} 次")
                continue
            if (
                stage in ("play", "after")
                and (match(a, "failed") > 0.84 or match(a, "again") > 0.78)
                and match(a, "claim3") <= 0.75
            ):
                # 结算页但没有领取按钮：失败就退出重开，否则说明奖励已领不了
                time.sleep(1.2)
                a = screen()
                if match(a, "claim3") > 0.75:
                    continue
                save(a, "peak_state")
                if match(a, "failed") > 0.84 and match(a, "exit") > 0.8 and fails < 2:
                    fails += 1
                    log("峰值营业失败，退出后重开", fails)
                    click(705, 990)
                    stage = "menu"
                    planned.clear()
                    last = time.monotonic()
                    time.sleep(1.8)
                    continue
                raise SystemExit(f"结算页没有可领取的奖励，已停止，共完成 {finished} 局，领奖 {claims} 次")
        if not peak and match(a, "daily") > 0.79:
            if stage == "play" and fast and quitting:
                raise SystemExit(f"退出后没有领奖页，已停止。共领奖 {claims} 次")
            if stage == "play":
                save(a)
                if fast:
                    raise SystemExit(f"点了开始仍在关卡列表，可能体力不足，已停止，速刷共 {fast_runs} 局")
                raise SystemExit("返回列表，未确认领奖")
            ls = levels(a)
            if not ls:
                continue
            if target is None:
                time.sleep(0.65)
                a = screen()
                ls = levels(a)
                if match(a, "daily") < 0.79 or not ls:
                    continue
                log("关卡星数", ls)
                save(a)
                if fast:
                    if len(ls) <= FAST_LEVEL:
                        raise SystemExit("「理论与实践」还没解锁")
                    target = FAST_LEVEL
                    click(230, 248 + target * 106.67)
                    time.sleep(0.85)
                    continue
                if ls == [3] * 7:
                    return log("全部七关满星")
                candidates = [
                    i for i, v in enumerate(ls) if v == 0 and i not in claimed
                ]
                if not candidates:
                    return log("无可继续的未通关关卡，已停止")
                target = candidates[0]
                click(230, 248 + target * 106.67)
                time.sleep(0.85)
                continue
            if match(a, "start") > 0.78 and len(ls) > target and (fast or ls[target] == 0):
                # 当前关卡外侧的亮边
                y = round(248 + 106.67 * target)
                if a[y - 20 : y + 20, 50:58, 1].max() < 230:
                    continue
                if fast:
                    fast_runs += 1
                    log("速刷「理论与实践」，第", fast_runs, "局")
                else:
                    log("开始第", target + 1, "关")
                click(1666, 933)
                stage = "play"
                cups, quitting, quits, quit_at, ending = 0, False, 0, 0.0, False
                last = time.monotonic()
                time.sleep(2)
            continue
        if (
            not peak
            and stage == "play"
            and match(a, "failed") > 0.84
            and (not fast or match(a, "claim3") <= 0.75)
            and match(a, "again") > 0.84
        ):
            if retries >= 2:
                raise SystemExit("重试次数达到上限")
            retries += 1
            planned.clear()
            last = time.monotonic()
            if fast:
                cups, quitting, quits, quit_at, ending = 0, False, 0, 0.0, False
                ops = 0
            log("重新挑战")
            click(1210, 990)
            time.sleep(2)
            continue
        if (fast or peak) and stage in ("play", "after") and match(a, "claim3") > 0.75:
            # 领奖页：跳过并退出 / 重新挑战 / 领取奖励（速刷消耗 20；峰值营业按页面当前选择领取）
            time.sleep(0.6)
            a = screen()
            if match(a, "claim3") <= 0.75:
                continue
            save(a, "reward")
            r = a[925:952, 1332:1362].astype(int)
            if ((r[:, :, 2] > 150) & (r[:, :, 1] < 100)).sum() > 30:
                # 消耗数字变红 = 体力不够，点领取会弹补充窗口
                raise SystemExit(
                    f"体力不足，不再领取，已停止。共领奖 {claims} 次"
                    + (f"，峰值营业完成 {finished} 局" if peak else "")
                )
            log("领取奖励，第", rounds if peak else fast_runs, "局")
            click(1298, 988)
            stage = "claim"
            claim_at = last = time.monotonic()
            time.sleep(1.5)
            continue
        if (fast or peak) and stage in ("play", "after") and match(a, "claim") > 0.75:
            save(a, "reward")
            raise SystemExit("无法核对该领奖页的行程消耗，已停止，请手动确认")
        if (fast or peak) and stage == "claim" and match(a, "claim3") > 0.75:
            if time.monotonic() - claim_at > 5:
                save(a)
                raise SystemExit(
                    f"领取奖励没有反应，可能体力不足，已停止。共领奖 {claims} 次"
                )
            continue
        if (fast or peak) and stage == "claim" and match(a, "exit") > 0.8 and match(a, "again") > 0.78:
            time.sleep(0.45)
            a = screen()
            if match(a, "exit") < 0.8 or match(a, "again") < 0.78 or match(a, "claim3") > 0.75:
                continue
            save(a, "received")
            claims += 1
            fails = retries = ops = 0
            log(f"已领取，累计 {claims} 次")
            target = 7 if peak else FAST_LEVEL
            if peak:
                rounds += 1
                started = time.monotonic()
                log("重新挑战，峰值营业第", rounds, "局")
            else:
                fast_runs += 1
                log("速刷：重新挑战，第", fast_runs, "局")
            click(1213, 988)
            stage = "play"
            cups, quitting, quits, quit_at, ending = 0, False, 0, 0.0, False
            planned.clear()
            last = time.monotonic()
            time.sleep(2)
            continue
        if (
            not (fast or peak)
            and stage == "play"
            and match(a, "claim") > 0.75
            and match(a, "cost") > 0.72
        ):
            time.sleep(0.85)
            a = screen()
            if match(a, "claim") < 0.75 or match(a, "cost") < 0.72:
                continue
            planned.clear()
            log("领取第", target + 1, "关奖励")
            save(a, "reward")
            click(1205, 990)
            claimed.add(target)
            stage = "claim"
            time.sleep(1)
            last = time.monotonic()
            continue
        if not (fast or peak) and stage == "claim" and match(a, "exit") > 0.8 and match(a, "again") > 0.78:
            time.sleep(0.45)
            a = screen()
            if match(a, "exit") < 0.8 or match(a, "again") < 0.78:
                continue
            save(a, "received")
            log("已领取，退出结算")
            click(705, 990)
            target = None
            stage = "menu"
            time.sleep(1.8)
            last = time.monotonic()
            continue
        if stage != "play":
            continue
        if match(a, "reset") > 0.84:
            click(1135, 640)
            planned.clear()
            time.sleep(0.7)
            continue
        if quitting:
            # 速刷：按 Esc 暂停，点「退出经营」，「结束经营」框点确认，结算后照常领奖
            now = time.monotonic()
            if match(a, "endrun") > 0.8:
                log("速刷：确认结束经营")
                click(1131, 640)
                ending = True
                last = now
                time.sleep(1.5)
                continue
            if ending:
                continue  # 结束动画，等结算页
            if match(a, "paused") > 0.75:
                save(a, "fast_quit")
                log("速刷：点击退出经营")
                click(191, 985)
                quit_at = last = now
                time.sleep(1.2)
                continue
            if now - quit_at > 2.5:
                if quits >= 4:
                    save(a)
                    raise SystemExit("速刷：没找到「退出经营」，已停止")
                quits += 1
                log("速刷：已做", cups, "杯，按 Esc 暂停")
                check()
                _key(0x1B, 1, True)
                time.sleep(0.06)
                _key(0x1B, 1, False)
                quit_at = now
            continue
        step = 0 if match(a, "beans") > 0.78 else 1 if match(a, "mix") > 0.78 else -1
        if step < 0:
            if match(a, "heat") > 0.75:
                heat(a)
            elif match(a, "foam") > 0.69:
                foam(a)
            continue
        if fast and cups >= FAST_CUPS:
            # 第 6 杯的点单界面出现，说明前 5 杯（含火候/奶泡）都已做完
            quitting = True
            continue
        if step not in planned:
            v = order(a, step)
            if v is not None:
                planned[step] = v
        items = planned.get(step)
        if items is None:
            continue
        got = selected(a, step)
        if any(j not in items for j in got):
            if reset >= 3:
                save(a)
                raise SystemExit("连续重置，已停止")
            log("重置", step, got, items)
            click(
                (
                    611
                    if match(a, "redo4") > 0.68
                    else 479 if match(a, "redo") > 0.68 else 347
                ),
                967,
            )
            reset += 1
            time.sleep(0.36)
            continue
        missing = [j for j in items if j not in got]
        if missing:
            clicks += 1
            if clicks > 9:
                save(a)
                raise SystemExit("无法确认选择，已停止")
            log("选择", step, items, got)
            click(*tile(missing[0]))
            if IS_LINUX:
                check()
                _linux_cmd({"op": "move", "x": round(0.7 * 1920), "y": round(0.78 * 1080)})
            else:
                r = w.RECT()
                u.GetClientRect(h, c.byref(r))
                p = w.POINT(round(0.7 * r.right), round(0.78 * r.bottom))
                u.ClientToScreen(h, c.byref(p))
                check()
                u.SetCursorPos(p.x, p.y)
            time.sleep(0.115)
            continue
        if match(a, "next") > 0.68 and a[976:1000, 1650:1720, 1].max() > 195:
            clicks = 0
            log("下一步", step, items)
            click(1610, 988)
            if step == 1:
                cups += 1
            planned.clear()
            reset = 0
            last = time.monotonic()
            time.sleep(0.36 if not step else (0.44 if target >= 4 else 1.5))


if __name__ == "__main__":
    STOP.unlink(missing_ok=True)
    RUNNING.write_text(str(os.getpid()))
    try:
        run()
    except SystemExit as e:
        log(e)
    except Exception:
        import traceback

        log(traceback.format_exc())
    finally:
        RUNNING.unlink(missing_ok=True)
