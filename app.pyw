"""SilverPalace 自动助手 — one window for both activities.

竞秘 · 红藤秘弈 : runs campaign.py (auto progression through difficulties and characters)
咖啡工坊         : runs coffee/coffee.py elevated (日常营业, 日常·速刷 or 峰值营业)
"""

import ctypes, json, os, re, socket, subprocess, sys, threading, time, tkinter as tk
from pathlib import Path

IS_LINUX = sys.platform.startswith("linux")
if not IS_LINUX:
    from ctypes import wintypes
else:
    wintypes = None

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
PY = Path(sys.executable) if IS_LINUX else Path(sys.executable).with_name("python.exe")
FROZEN = getattr(
    sys, "frozen", False
)  # running as SilverPalace.exe: one exe runs every part (see bottom)
CARD_LOG, COFFEE_DIR = ROOT / "auto.log", (ROOT if FROZEN else ROOT / "coffee")


def elevate():
    """The game runs as administrator, so clicks and keys only reach it from an administrator process.
    Ask once when the window opens; without it the helper does not open. Returns True if this process may go on."""
    if IS_LINUX:
        return True
    if ctypes.windll.shell32.IsUserAnAdmin():
        return True
    h = ctypes.windll.user32.FindWindowW(None, "SilverPalace 自动助手")
    if h:  # already open (as administrator): just bring it forward
        ctypes.windll.user32.ShowWindow(h, 9)
        ctypes.windll.user32.SetForegroundWindow(h)
        return False
    if FROZEN:
        exe, args = sys.executable, ""
    else:
        exe, args = str(PY.with_name("pythonw.exe")), f'-I -X utf8 "{Path(__file__).resolve()}"'
    if ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, args, str(ROOT), 1) <= 32:
        ctypes.windll.user32.MessageBoxW(
            None,
            "需要管理员权限才能使用。\n\n游戏以管理员身份运行，脚本也必须是管理员，点击和按键才能送到游戏里。\n"
            "请重新打开本程序，弹出「是否允许此应用更改设备」时点「是」。",
            "SilverPalace 自动助手",
            0x30,
        )
    return False


def sub(mode):
    """Command line that runs one part: the exe with a mode word, or the plain script in development."""
    if FROZEN:
        return [sys.executable, mode]
    return [
        str(PY),
        "-I",
        "-X",
        "utf8",
        str({"card": ROOT / "campaign.py", "clicker": ROOT / "clicker.py"}[mode]),
    ]


COFFEE_LOG = COFFEE_DIR / "coffee.log"
if not IS_LINUX:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
        "SilverPalace.AutoHelper"
    )

from PIL import ImageTk
from artwork import banner
import tempfile

BG = "#10171b"
PANEL = "#182328"
CARD = "#223136"
LINE = "#2b3b40"
TEXT = "#f4f1e9"
MUTED = "#a1b1b4"
GOLD = "#e7c78c"
GREEN = "#76ddbe"
RED = "#ff9587"
FONT = "Noto Sans CJK SC" if IS_LINUX else "Microsoft YaHei UI"


def font(size, bold=False, family=FONT):
    return (family, -size, "bold" if bold else "normal")


def label(parent, txt, size=14, color=TEXT, bold=False, **kw):
    return tk.Label(
        parent, text=txt, font=font(size, bold), fg=color, bg=parent["bg"], bd=0, **kw
    )


def find_game(u):
    """The game window. A File Explorer window on a folder named SilverPalace has the same title: skip it."""
    for title in ("SilverPalace  ", "SilverPalace"):
        h = 0
        while True:
            h = u.FindWindowExW(None, h, None, title)
            if not h:
                break
            c = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(h, c, 64)
            if c.value not in ("CabinetWClass", "ExploreWClass"):
                return h
    return 0


def clicker_ping():
    try:
        with socket.create_connection(("127.0.0.1", 47321), timeout=0.25) as s:
            s.sendall(b'{"op":"ping"}')
            return json.loads(s.recv(4096).decode())
    except (ValueError, OSError):
        return None


def game_status():
    if IS_LINUX:
        r = clicker_ping()
        if not r or not r.get("ok"):
            return False, "助手未启动"
        if not r.get("vk"):
            return False, "未检测到游戏画面"
        if not r.get("ei"):
            return False, "未检测到 /dev/uinput 输入权限"
        box = r.get("box") or {}
        w, h = int(box.get("width", 0)), int(box.get("height", 0))
        return (w, h) == (1920, 1080), f"{w} × {h}"
    u = ctypes.windll.user32
    h = find_game(u)
    if not h:
        return False, "未检测到游戏"
    if u.IsIconic(h):
        return False, "请还原游戏窗口"
    r = wintypes.RECT()
    u.GetClientRect(h, ctypes.byref(r))
    return (r.right, r.bottom) == (1920, 1080), f"{r.right} × {r.bottom}"


def clicker_up():
    r = clicker_ping()
    return bool(r and r.get("ok"))


def tail(path, n=400):
    try:
        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size - 100000))
            return f.read().decode("utf8", "replace").splitlines()[-n:]
    except OSError:
        return []


def pid_alive(pid):
    if pid <= 0:
        return False
    if IS_LINUX:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = wintypes.HANDLE
    h = k.OpenProcess(0x100000, False, pid)
    if not h:
        return k.GetLastError() == 5
    try:
        return k.WaitForSingleObject(wintypes.HANDLE(h), 0) == 258
    finally:
        k.CloseHandle(wintypes.HANDLE(h))


def coffee_running():
    try:
        return pid_alive(int((COFFEE_DIR / "running.flag").read_text()))
    except (OSError, ValueError):
        return False


class Button(tk.Canvas):
    def __init__(self, parent, title, cmd, primary=False, w=100, height=42):
        super().__init__(
            parent,
            bg=parent["bg"],
            height=height,
            width=w,
            bd=0,
            highlightthickness=0,
            takefocus=1,
        )
        self.cmd = cmd
        self.primary = primary
        self.title = title
        self.enabled = True
        self.hover = False
        self.bind("<Configure>", self.paint)
        self.bind("<Enter>", lambda e: self.over(True))
        self.bind("<Leave>", lambda e: self.over(False))
        self.bind("<ButtonRelease-1>", lambda e: self.enabled and self.hover and cmd())
        for k in ("<Return>", "<space>"):
            self.bind(k, lambda e: self.enabled and cmd())
        self.bind("<FocusIn>", self.paint)
        self.bind("<FocusOut>", self.paint)

    def over(self, v):
        self.hover = v
        self.paint()

    def set(self, state, title=None):
        if self.enabled == state and title in (None, self.title):
            return
        self.enabled = state
        self.title = title or self.title
        self.paint()

    def paint(self, *_):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10:
            return
        self.delete("all")
        self.config(cursor="hand2" if self.enabled else "arrow")
        hot = self.hover or self.focus_get() == self
        bg = (
            ("#f4d9a3" if hot else GOLD)
            if self.primary
            else ("#32484d" if hot else CARD)
        )
        fg = BG if self.primary else TEXT
        if not self.enabled:
            bg, fg = "#1c282d", "#7a8c90"
        self.create_rectangle(10, 1, w - 10, h - 1, fill=bg, outline="")
        for x in (0, w - 20):
            for y in (1, h - 21):
                self.create_oval(x, y, x + 20, y + 20, fill=bg, outline="")
        self.create_rectangle(0, 11, w, h - 11, fill=bg, outline="")
        self.create_text(
            w / 2, h / 2, text=self.title, font=font(15, self.primary), fill=fg
        )


class ModeCard(tk.Canvas):
    """Big selectable tile (咖啡工坊): gold border and a tick when chosen."""

    def __init__(self, parent, var, value, title, sub, cmd):
        super().__init__(parent, bg=parent["bg"], height=70, bd=0, highlightthickness=0)
        self.var, self.value, self.title, self.sub, self.cmd = var, value, title, sub, cmd
        self.enabled = True
        self.hover = False
        self.bind("<Configure>", self.paint)
        self.bind("<Enter>", lambda e: self._over(True))
        self.bind("<Leave>", lambda e: self._over(False))
        self.bind("<ButtonRelease-1>", self.pick)
        var.trace_add("write", lambda *_: self.paint())

    def _over(self, v):
        self.hover = v
        self.paint()

    def pick(self, *_):
        if self.enabled and self.var.get() != self.value:
            self.var.set(self.value)
            self.cmd()

    def set(self, enabled):
        if enabled != self.enabled:
            self.enabled = enabled
            self.paint()

    def paint(self, *_):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 20:
            return
        self.delete("all")
        on = self.var.get() == self.value
        fill = "#2c3328" if on else ("#2a3a3f" if self.hover and self.enabled else CARD)
        edge = GOLD if on else LINE
        r, x0, y0, x1, y1 = 12, 1, 1, w - 2, h - 2
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
               x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        self.create_polygon(pts, smooth=True, fill=fill, outline=edge, width=2 if on else 1)
        dim = not self.enabled and not on
        self.create_text(18, h / 2 - 11, text=self.title, anchor="w",
                         fill=MUTED if dim else (GOLD if on else TEXT), font=font(18, True))
        self.create_text(18, h / 2 + 14, text=self.sub, anchor="w", fill=MUTED, font=font(12))
        cx, cy = w - 24, h / 2
        if on:
            self.create_oval(cx - 11, cy - 11, cx + 11, cy + 11, fill=GOLD, outline="")
            self.create_line(cx - 5, cy, cx - 1, cy + 4, cx + 6, cy - 5, fill=BG, width=3,
                             capstyle="round", joinstyle="round")
        else:
            self.create_oval(cx - 10, cy - 10, cx + 10, cy + 10, outline=MUTED, width=1.5)
        self.config(cursor="hand2" if self.enabled else "arrow")


class Hero(tk.Canvas):
    def __init__(self, p):
        super().__init__(p, bg=BG, height=152, highlightthickness=0, bd=0)
        self.key = None
        self.info = None
        self.bind("<Configure>", self.draw)

    def draw(self, *_):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 50 or not self.info:
            return
        coffee, running, caption, mode = self.info
        key = (w, h, coffee)
        if key != self.key:
            self.photo = ImageTk.PhotoImage(banner(w, h, coffee))
            self.key = key
        self.delete("all")
        self.create_image(0, 0, image=self.photo, anchor="nw")
        self.create_text(
            22,
            27,
            text="C O F F E E    /    0 2" if coffee else "C A R D S    /    0 1",
            anchor="w",
            fill=GOLD,
            font=font(12, True, "Georgia"),
        )
        self.create_text(
            20,
            65,
            text="咖啡工坊" if coffee else "红藤秘弈",
            anchor="w",
            fill=TEXT,
            font=font(30, True),
        )
        self.create_text(
            22, 98, text=caption, anchor="w", fill="#e3ded0", font=font(14)
        )
        c = GREEN if running else GOLD
        self.create_oval(23, 123, 31, 131, fill=c, outline="")
        self.create_text(
            40,
            127,
            text="正在运行" if running else "待启动",
            anchor="w",
            fill=c,
            font=font(13, True),
        )
        self.create_text(113, 127, text=mode, anchor="w", fill="#cfdbd5", font=font(13))

    def refresh(self, *info):
        if info != self.info:
            self.info = info
            self.draw()


def pretty(line):
    line = re.sub(r"(?i)UID\s*[:：]?\s*\d+", "UID:****", line)  # old logs may still hold it
    stamp = line[:8] if re.match(r"\d\d:\d\d:\d\d ", line) else ""
    body = line[9:] if stamp else line
    m = re.match(
        r"(\d+/\d+) (\d+) / (\d+) 出弃 (\d+) (\d+) .*? (\S+) (\d+) (play|discard) (\[.*?\])",
        body,
    )
    if m:
        action = "出牌" if m[8] == "play" else "弃牌"
        return (
            stamp,
            action,
            f"{m[1]}  ·  {m[6]}  预计 {int(m[7]):,} 分    牌位 {m[9]}",
            GOLD,
        )
    if body.startswith("商店 "):
        return stamp, "商店", "剩余线索  " + body.split()[1], "#8fbfe2"
    if body.startswith("买入 "):
        s = body.split()
        if len(s) > 3:
            return stamp, "买入", f"{s[1]}  ·  花费 {s[2]}   剩余 {s[3]}", GOLD
    for pat, name, c in [
        ("STOP|异常|失败|出错|停止|没有启动", "提示", RED),
        ("^胜利|通关|已领取|满星", "完成", GREEN),
        ("选择|下一步|火候|打发", "制作", GOLD),
    ]:
        if re.search(pat, body):
            return stamp, name, body[:130], c
    return stamp, "记录", body[:130], MUTED


# 名称、卡片摘要、顶部操作说明
COFFEE_MODES = {
    "daily": ("日常营业", "未通关关卡", "逐关挑战未通关关卡，自动领取奖励"),
    "fast": ("日常·速刷", "20 行程 / 次", "理论与实践 · 做完 5 杯退出，领奖后重开"),
    "peak": ("峰值营业", "每局做满", "按当前选择自动领奖并重开，消耗以游戏显示为准"),
}


class App(tk.Tk):
    WIN_FILE = ROOT / "window.txt"

    def __init__(self):
        super().__init__()
        self.title("SilverPalace 自动助手")
        self.configure(bg=BG)
        self.proc = None
        self.page = "card"
        self.busy = False
        self.pending = 0
        self.restart_timer = None
        self.first = True
        self.mode = tk.StringVar(value="daily")
        self.enhanced = tk.BooleanVar(value=False)
        self.verify_selection = tk.BooleanVar(value=True)
        self.rewards = tk.BooleanVar(value=True)
        self.log_key = None
        self.demo = "--preview" in sys.argv
        self.valid = False
        self.started, self.started_at = time.time(), time.strftime("%H:%M:%S")
        self.link = False
        self.last_watch = 0
        self.minsize(504, 640)
        self.geometry(self.place())
        self.protocol("WM_DELETE_WINDOW", self.close)
        if IS_LINUX:
            png = ROOT / "icon_public.png"
            if png.exists():
                try:
                    self._icon_img = tk.PhotoImage(file=str(png))
                    self.iconphoto(True, self._icon_img)
                except Exception:
                    pass
        else:
            ico = next(
                (p for p in (ROOT / "icon.ico", ROOT / "icon_public.ico") if p.exists()),
                None,
            )
            if ico:
                self.iconbitmap(default=str(ico))
            try:
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    ctypes.windll.user32.GetParent(self.winfo_id()),
                    20,
                    ctypes.byref(ctypes.c_int(1)),
                    4,
                )
            except Exception:
                pass

        def row(parent=self, bg=BG, pad=0, top=0):
            r = tk.Frame(parent, bg=bg)
            r.pack(fill="x", padx=pad, pady=(top, 0))
            return r

        bar = row(pad=22, top=16)
        mark = tk.Canvas(bar, width=32, height=36, bg=BG, highlightthickness=0)
        mark.pack(side="left")
        mark.create_polygon(
            15, 1, 29, 18, 15, 35, 1, 18, fill="", outline=GOLD, width=1
        )
        mark.create_polygon(
            15, 5, 18, 15, 26, 18, 18, 21, 15, 31, 12, 21, 4, 18, 12, 15, fill=GOLD
        )
        tk.Label(
            bar, text="SilverPalace", bg=BG, fg=TEXT, font=font(23, True, "Georgia")
        ).pack(side="left", padx=9)
        self.diag = label(bar, "环境检查  ›", 14, GOLD, True, cursor="hand2")
        self.diag.pack(side="right")
        self.diag.bind("<Button-1>", self.inspect)
        nav = row(pad=23, top=15)
        self.tabs = {}
        for k, n in [("card", "竞秘"), ("coffee", "咖啡工坊")]:
            f = tk.Frame(nav, bg=BG)
            f.pack(side="left", padx=(0, 26))
            t = label(f, n, 16, TEXT, True, cursor="hand2")
            t.pack(pady=(0, 9))
            b = tk.Frame(f, bg=GOLD, height=2)
            b.pack(fill="x")
            t.bind("<Button-1>", lambda e, key=k: self.show(key))
            self.tabs[k] = (t, b)
        self.status = label(nav, "", 13, MUTED)
        self.status.pack(side="right", pady=(0, 8))
        tk.Frame(self, height=1, bg=LINE).pack(fill="x")
        main = tk.Frame(self, bg=BG)
        main.pack(fill="both", expand=True, padx=22)
        self.hero = Hero(main)
        self.hero.pack(fill="x", pady=(16, 0))
        self.settings = row(main, top=11)
        self.modes = tk.Frame(main, bg=BG)
        self.coffee_hint = label(self.settings, "", 13, GOLD)
        self.mode_cards = []
        for i, (val, (name, sub, _)) in enumerate(COFFEE_MODES.items()):
            self.modes.columnconfigure(i, weight=1, uniform="mode")
            m = ModeCard(self.modes, self.mode, val, name, sub, self.refresh)
            m.grid(row=0, column=i, sticky="ew", padx=(0, 10) if i < len(COFFEE_MODES) - 1 else 0)
            self.mode_cards.append(m)
        self.controls = []
        self.strategy_row = tk.Frame(main, bg=BG)
        self.smart = tk.Checkbutton(
            self.strategy_row, text="新策略（测试）", variable=self.enhanced,
            command=self.update_strategy_hint,
        )
        self.smart.pack(side="left")
        self.strategy_hint = label(self.strategy_row, "", 14, MUTED)
        self.strategy_hint.pack(side="left", padx=(8, 0))
        self.update_strategy_hint()
        self.compare = tk.Button(
            self.strategy_row, text="模拟胜率", command=self.compare_strategies,
            font=font(15, True), bg=BG, fg=GOLD, activebackground=BG,
            activeforeground=TEXT, bd=0, highlightthickness=0, cursor="hand2",
        )
        self.compare.pack(side="right")
        self.reward = tk.Checkbutton(
            self.settings,
            text="自动领奖",
            variable=self.rewards,
            command=self.refresh,
        )
        self.verify = tk.Checkbutton(
            self.settings, text="选牌校验", variable=self.verify_selection,
            command=self.refresh,
        )
        for c in [self.reward, self.smart, self.verify, *self.controls]:
            c.config(
                bg=BG,
                selectcolor=CARD,
                fg=TEXT,
                activebackground=BG,
                activeforeground=GOLD,
                font=font(18, True),
                highlightthickness=0,
                bd=0,
                cursor="hand2",
            )
        self.reward_hint = label(self.settings, "每次 5 行程，不自动补充", 14, MUTED)
        self.help = label(self.settings, "操作说明", 15, MUTED, cursor="hand2")
        self.help.pack(side="right")
        self.help.bind("<Button-1>", self.inspect)
        actions = row(main, top=12)
        self.start_btn = Button(actions, "开始竞秘", self.start, True)
        self.start_btn.pack(side="left", fill="x", expand=True)
        self.stop_btn = Button(actions, "停止   F8", self.stop, w=115)
        self.stop_btn.pack(side="left", padx=(10, 0))
        self.reload = Button(actions, "重启", self.restart, w=78)
        self.reload.pack(side="left", padx=(10, 0))
        self.stats = row(main, PANEL, top=16)
        self.boxes = []
        for i in range(4):
            self.stats.columnconfigure(i, weight=1, uniform="equal")
            f = tk.Frame(self.stats, bg=PANEL)
            f.grid(row=0, column=i, sticky="ew", pady=13)
            title = label(f, "", 13, MUTED)
            title.pack()
            num = label(f, "", 21, GOLD if i == 0 else TEXT, True)
            num.pack(pady=(4, 0))
            self.boxes.append((title, num))
        logrow = row(main, top=17)
        label(logrow, "运行记录", 16, TEXT, True).pack(side="left")
        for name, cmd in [("打开日志", self.open_log), ("复制", self.copy_log)]:
            b = label(logrow, name, 13, GOLD, cursor="hand2")
            b.pack(side="right", padx=(15, 0))
            b.bind("<Button-1>", cmd)
        footer = tk.Frame(self, bg=PANEL)
        footer.pack(side="bottom", fill="x")
        self.foot = label(footer, "", 13, MUTED)
        self.foot.pack(side="left", padx=22, pady=10)
        self.hint = label(footer, "F7 开始  ·  F8 停止" if IS_LINUX else "F8  停止", 13, GOLD, True)
        self.hint.pack(side="right", padx=22)
        self.log = tk.Text(
            main,
            bg=BG,
            fg=TEXT,
            font=font(14),
            relief="flat",
            bd=0,
            highlightthickness=0,
            state="disabled",
            wrap="word",
            spacing1=7,
            spacing3=6,
            width=1,
            height=1,
        )
        self.log.pack(fill="both", expand=True, pady=(9, 12))
        self.log.tag_configure(
            "time", foreground=MUTED, font=font(13, False, "Consolas")
        )
        for c in (RED, GREEN, GOLD, MUTED, "#8fbfe2"):
            self.log.tag_configure(c, foreground=c)
        self.toast_label = label(self, "", 14, BG, True)
        self.toast_label.config(bg=GOLD, padx=14, pady=10)
        self._hotkeys = None
        self._hotkey_q = []
        self.show("card")
        if IS_LINUX and not self.demo:
            if not clicker_up():
                try:
                    subprocess.Popen(
                        globals()["sub"]("clicker"),
                        cwd=str(ROOT),
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                except OSError:
                    pass
            try:
                from linux_uinput import GlobalHotkeyListener, KEY_F7, KEY_F8

                def _on_f8():
                    try:
                        (ROOT / "card.stop").touch()
                        (COFFEE_DIR / "stop.flag").write_text("stop")
                    except OSError:
                        pass
                    self._hotkey_q.append("stop")

                self._hotkeys = GlobalHotkeyListener(
                    {
                        KEY_F7: lambda: self._hotkey_q.append("start"),
                        KEY_F8: _on_f8,
                    }
                )
                self._hotkeys.start()
                self.after(100, self._poll_hotkeys)
            except OSError:
                pass
        self.tick()
        if self.demo:
            self.title("SilverPalace 自动助手 · 只读预览")

    def _poll_hotkeys(self):
        while self._hotkey_q:
            act_name = self._hotkey_q.pop(0)
            if act_name == "start":
                self.start()
            elif act_name == "stop":
                self.stop()
        self.after(100, self._poll_hotkeys)

    def place(self):
        if IS_LINUX:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            right, bottom = sw, sh
        else:
            r = wintypes.RECT()
            ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0)
            right, bottom = r.right, r.bottom
        try:
            w, h, x, y = map(
                int,
                re.fullmatch(
                    r"(\d+)x(\d+)\+(\d+)\+(\d+)", self.WIN_FILE.read_text()
                ).groups(),
            )
            if w >= 504 and h >= 640 and x + w <= right and y + h <= bottom:
                return f"{w}x{h}+{x}+{y}"
        except Exception:
            pass
        w = min(580, right - 25)
        h = min(810, bottom - 65)
        return f"{w}x{h}+{max(0, right-w-18)}+24"

    def close(self):
        if getattr(self, "_hotkeys", None) is not None:
            self._hotkeys.stop()
        if self.state() == "normal" and not self.demo:
            try:
                self.WIN_FILE.write_text(self.geometry())
            except OSError:
                pass
        self.destroy()

    def cancel_restart(self):
        if self.restart_timer is not None:
            self.after_cancel(self.restart_timer)
            self.restart_timer = None

    def show(self, key):
        if key != self.page:
            self.cancel_restart()
        self.page = key
        self.log_key = None
        for k, (lbl, line) in self.tabs.items():
            lbl.config(fg=GOLD if key == k else MUTED)
            line.config(bg=GOLD if key == k else BG)
        for c in (self.reward, self.reward_hint, self.verify, *self.controls):
            c.pack_forget()
        for c in ([self.reward, self.reward_hint, self.verify] if key == "card" else self.controls):
            c.pack(side="left", padx=(0, 13))
        if key == "card":
            self.coffee_hint.pack_forget()
            self.modes.pack_forget()
            self.strategy_row.pack(fill="x", pady=(6, 0), after=self.settings)
        else:
            self.strategy_row.pack_forget()
            self.coffee_hint.pack(side="left")
            self.modes.pack(fill="x", pady=(10, 0), after=self.settings)
        self.refresh()

    def toast(self, msg):
        self.toast_label.config(text=msg)
        self.toast_label.place(relx=0.5, rely=0.91, anchor="s")
        self.after(3500, self.toast_label.place_forget)

    def update_strategy_hint(self):
        self.strategy_hint.config(text=(
            "满槽时可能自动卖卡" if self.enhanced.get() else "旧策略打不过时再试"
        ))

    def compare_strategies(self):
        from tkinter import messagebox

        messagebox.showinfo(
            "新策略 · 离线模拟胜率",
            "默认使用旧策略。遇到打不过的关卡时，可以勾选新策略试试。"
            "E_s 会评估补牌和知情者搭配。14 回合关卡满槽时可能自动卖出知情者换卡，出售后无法撤销。\n\n"
            "每关 600 组配对模拟（默认旧策略 → E_s 研究版）\n"
            "阿芙 III　　  36.7% → 64.2%\n"
            "红蔷薇 VIII　72.0% → 94.0%\n\n"
            "模拟结果不代表实际胜率。发布版增加了卖卡保护和同分带牌调整，部分对局仍可能由胜转负。",
            parent=self,
        )

    def inspect(self, event=None):
        from tkinter import messagebox

        ok, desc = game_status()
        info = (
            "游戏窗口    " + desc + ("   ✓" if ok else "   ·  需要 1920 × 1080 客户区")
        )
        info += "\n点击助手    " + (
            "已连接" if self.link else "开始竞秘时请求管理员权限"
        )
        info += "\n运行目录    " + ("可写" if self.valid else "请解压到可写目录")
        info += "\n\n请打开中文版游戏，推荐窗口或无边框模式。\n竞秘请进入角色、选关或对局页面。咖啡请先打开对应营业页。\n\n运行时请勿移动鼠标或最小化游戏。咖啡需要保持前台。按 F8 停止。\n竞秘默认自动领奖，每次需 5 行程，不购买补充。日常营业会消耗空闲行程领取奖励。\n日常·速刷每次领奖消耗 20 行程，峰值营业按当前选择自动领奖，行程消耗以游戏显示为准。\n两种循环模式均在行程不足时停止，不自动补充。"
        messagebox.showinfo("环境检查与操作说明", info, parent=self)

    def lines(self):
        return tail(CARD_LOG if self.page == "card" else COFFEE_LOG)

    def open_log(self, event):
        path = CARD_LOG if self.page == "card" else COFFEE_LOG
        if path.is_file():
            if IS_LINUX:
                subprocess.Popen(["xdg-open", str(path)])
            else:
                os.startfile(path)
        else:
            self.toast("首次运行后生成日志")

    def copy_log(self, event):
        lines = self.lines()
        if not lines:
            return self.toast("暂无可复制的记录")
        self.clipboard_clear()
        self.clipboard_append("\n".join(lines[-60:]))
        self.toast("已复制最近的记录")

    def note(self, msg, coffee=False):
        """Put a failure where the user looks: a line in 运行记录 (and a toast)."""
        msg = re.sub(r"(?i)UID\s*[:：]?\s*\d+", "UID:****", msg)
        try:
            with open(COFFEE_LOG if coffee else CARD_LOG, "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + msg + "\n")
        except OSError:
            pass
        self.log_key = None
        self.toast(msg.split("：")[0][:42])

    def crash_text(self, mode):
        """Last useful lines of a part's crash report, or ''."""
        lines = []
        for p in (ROOT / f"{mode}_error.txt",) + ((ROOT / "pilot_run.txt",) if mode == "card" else ()):
            try:
                if p.stat().st_mtime > self.started - 2:
                    lines = [l.strip() for l in p.read_text("utf-8", "replace").splitlines() if l.strip()]
                    break
            except OSError:
                pass
        return " / ".join(lines[-3:])[:300]

    @staticmethod
    def log_size(path):
        try:
            return path.stat().st_size
        except OSError:
            return 0

    def check_card(self, proc, pos):
        """8 s after launching `proc`: if it already died without logging anything, say why."""
        if proc.poll() is None:
            return
        if self.log_size(CARD_LOG) > pos:
            return  # it logged something itself (a STOP reason, …): that line already explains
        why = self.crash_text("card")
        self.note(f"启动失败：竞秘脚本刚启动就退出了（代码 {proc.returncode}）。"
                  + (f"原因：{why}" if why else "可能被杀毒软件拦截，请把本程序加入信任后重试。"))

    def check_coffee(self, pos, deadline):
        """Coffee starts elevated (no process handle): wait up to ~40 s for its flag or first log line."""
        if coffee_running() or self.log_size(COFFEE_LOG) != pos:
            return
        why = self.crash_text("coffee")
        if not why and time.monotonic() < deadline:
            self.after(4000, lambda: self.check_coffee(pos, deadline))
            return
        self.note("启动失败：咖啡脚本没有运行起来。"
                  + (f"原因：{why}" if why else "可能是管理员权限没通过，或被杀毒软件拦截。"), coffee=True)

    def card_active(self):
        if self.proc and self.proc.poll() is None:
            return True
        try:
            return pid_alive(int((ROOT / "campaign.pid").read_text()))
        except (OSError, ValueError):
            return False

    def start(self):
        self.cancel_restart()
        if self.demo:
            return self.toast("预览模式不会操作游戏")
        if (
            self.busy
            or self.card_active()
            or coffee_running()
            or self.pending > time.monotonic()
        ):
            return self.toast("请先停止正在运行的任务")
        ok, desc = game_status()
        if not ok or not self.valid:
            self.note("没有启动：" + ("程序所在文件夹不能写入，请解压到桌面或 D 盘等普通文件夹"
                                    if ok else f"游戏窗口 {desc}，需要中文版游戏、画面 1920 × 1080"), self.page != "card")
            return self.inspect()
        self.started, self.started_at = time.time(), time.strftime("%H:%M:%S")
        self.busy = True
        self.refresh()
        try:
            if self.page == "card":
                if not clicker_up():
                    if IS_LINUX:
                        subprocess.Popen(
                            sub("clicker"),
                            cwd=str(ROOT),
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                    else:
                        exe, args = (
                            (sys.executable, "clicker")
                            if FROZEN
                            else (
                                str(PY.with_name("pythonw.exe")),
                                f'-I "{ROOT / "clicker.py"}"',
                            )
                        )
                        if (
                            ctypes.windll.shell32.ShellExecuteW(
                                None, "runas", exe, args, str(ROOT), 1
                            )
                            <= 32
                        ):
                            raise OSError("没有启动：管理员权限被取消。点击助手需要管理员权限，弹窗时请点「是」")
                    self.toast("正在启动点击助手…")
                    self.until = time.monotonic() + 18
                    self.after(350, self.wait_helper)
                    return
                self.launch_card()
            else:
                (COFFEE_DIR / "stop.flag").unlink(missing_ok=True)
                if IS_LINUX:
                    cmd = [str(PY), "-B", str(COFFEE_DIR / "coffee.py")]
                    if self.mode.get() in ("peak", "fast"):
                        cmd.append(self.mode.get())
                    subprocess.Popen(
                        cmd,
                        cwd=str(COFFEE_DIR),
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                else:
                    suffix = {"peak": " peak", "fast": " fast"}.get(self.mode.get(), "")
                    exe, args = (
                        (sys.executable, "coffee" + suffix)
                        if FROZEN
                        else (
                            str(PY.with_name("pythonw.exe")),
                            f'-B "{COFFEE_DIR / "coffee.py"}"' + suffix,
                        )
                    )
                    if (
                        ctypes.windll.shell32.ShellExecuteW(
                            None, "runas", exe, args, str(COFFEE_DIR), 1
                        )
                        <= 32
                    ):
                        raise OSError("没有启动：管理员权限被取消。咖啡脚本需要管理员权限，弹窗时请点「是」")
                self.pending = time.monotonic() + 6
                pos, deadline = self.log_size(COFFEE_LOG), time.monotonic() + 40
                self.after(12000, lambda: self.check_coffee(pos, deadline))
        except OSError as e:
            msg = str(e)
            self.note(msg if msg.startswith("没有启动") else f"启动失败：{msg}", self.page != "card")
        self.busy = False
        self.refresh()

    def wait_helper(self):
        if not self.busy:
            return
        if clicker_up():
            try:
                self.launch_card()
            except OSError as e:
                self.note(f"启动失败：{e}")
        elif time.monotonic() < self.until:
            self.after(450, self.wait_helper)
            return
        else:
            why = self.crash_text("clicker")
            self.note("启动失败：点击助手 18 秒没有响应。"
                      + (f"原因：{why}" if why else "可能被杀毒软件拦截，或本机端口 47321 被占用。请把本程序加入杀毒软件信任后重试。"))
        self.busy = False
        self.refresh()

    def launch_card(self):
        ok, desc = game_status()
        if not ok:
            return self.note(f"没有启动：游戏窗口 {desc}，需要画面 1920 × 1080 且不能最小化")
        if self.card_active() or coffee_running():
            return self.note("没有启动：已有任务在运行，请先停止")
        args = sub("card") + (["--rewards"] if self.rewards.get() else [])
        args.append("--enhanced" if self.enhanced.get() else "--classic")
        if not self.verify_selection.get():
            args.append("--skip-selection-check")
        pos = self.log_size(CARD_LOG)
        with open(ROOT / "pilot_run.txt", "a", encoding="utf8") as out:
            popen_kw = dict(
                cwd=str(ROOT),
                stdout=out,
                stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONIOENCODING": "utf-8:replace", "PYTHONUTF8": "1"},
            )
            if not IS_LINUX:
                popen_kw["creationflags"] = subprocess.CREATE_NO_WINDOW
            self.proc = subprocess.Popen(args, **popen_kw)
        self.after(8000, lambda p=self.proc: self.check_card(p, pos))

    def stop(self):
        self.cancel_restart()
        if self.demo:
            return
        if self.busy:
            self.busy = False
            self.refresh()
            return self.toast("已取消启动")
        card_on, coffee_on = self.card_active(), coffee_running()
        if coffee_on or (self.page == "coffee" and not card_on):  # stop what is running, whichever tab is shown
            (COFFEE_DIR / "stop.flag").write_text("stop")
            self.pending = 0
        if card_on or (self.page == "card" and not coffee_on):
            (ROOT / "card.stop").touch()
            try:
                pid = int((ROOT / "campaign.pid").read_text())
            except (OSError, ValueError):
                pid = self.proc.pid if self.proc else 0
            self.after(40000, lambda p=pid: self.force_stop(p))
        self.toast("已请求停止")
        self.refresh()

    def force_stop(self, pid):
        """A run hung inside OCR or a socket never reads card.stop: end it after 40 s.
        Only the process that was asked to stop: a run started since then is left alone."""
        try:
            current = int((ROOT / "campaign.pid").read_text())
        except (OSError, ValueError):
            current = self.proc.pid if self.proc and self.proc.poll() is None else 0
        if not pid or current != pid or not pid_alive(pid) or not (ROOT / "card.stop").exists():
            return
        try:
            if self.proc and self.proc.pid == pid and self.proc.poll() is None:
                self.proc.kill()
            else:
                os.kill(pid, 9)
            (ROOT / "campaign.pid").unlink(missing_ok=True)
            self.note("已强制停止：竞秘脚本 40 秒内没有响应停止")
        except OSError:
            pass

    def restart(self):
        self.stop()

        deadline = time.monotonic() + 15
        def wait_stop():
            self.restart_timer = None
            if self.page != "card" or time.monotonic() > deadline:
                return self.toast("重启已取消")
            if not self.card_active():
                self.start()
            else:
                self.restart_timer = self.after(400, wait_stop)

        self.restart_timer = self.after(600, wait_stop)

    def refresh(self):
        card = self.page == "card"
        active = self.card_active()
        coffee = coffee_running() or self.pending > time.monotonic()
        running = active if card else coffee
        ready, desc = game_status()
        self.status.config(
            text=desc + ("   ·   助手在线" if self.link else ""),
            fg=GREEN if ready else GOLD,
        )
        if card:
            start_title = "开始竞秘"
            self.reward_hint.config(text="每次 5 行程，不补充")
            self.verify.config(fg=TEXT if self.verify_selection.get() else GOLD)
            mode = "自动领奖" if self.rewards.get() else "跳过领奖"
            caption = ("逐关挑战，通关后切换角色" if self.verify_selection.get()
                       else "已关闭选牌校验，漏点可能导致出错牌")
        else:
            mode, _, caption = COFFEE_MODES[self.mode.get()]
            start_title = ("开始" if self.mode.get() == "daily" else "开始循环 · ") + mode
            self.coffee_hint.config(text=(
                "领奖消耗空闲行程，跳过已通关关卡" if self.mode.get() == "daily"
                else "循环领奖，行程不足时停止，不自动补充"
            ))
        self.hero.refresh(not card, running, caption, mode)
        self.foot.config(
            text=(
                "只读预览  ·  不会操作游戏"
                if self.demo
                else (
                    "运行时请勿移动鼠标或最小化游戏"
                    if ready
                    else "请打开中文版游戏，客户区设为 1920 × 1080"
                )
            )
        )
        for c in [self.reward, self.smart, self.verify, *self.controls]:
            c.config(state="disabled" if running or self.busy else "normal")
        for m in self.mode_cards:
            m.set(not (running or self.busy))
        self.start_btn.set(
            not (active or coffee or self.busy),
            (
                "正在连接…"
                if self.busy
                else "运行中" if running else start_title
            ),
        )
        self.stop_btn.set(running or self.busy or self.restart_timer is not None)
        self.reload.set(card and running)
        if not card:
            self.reload.pack_forget()
        elif not self.reload.winfo_manager():
            self.reload.pack(side="left", padx=(10, 0))
        lines = self.lines()
        if self.log_key == lines:
            return
        self.log_key = lines
        marker = "自动推关开始" if card else "开始，F8"
        last = max((i for i, l in enumerate(lines) if marker in l), default=0)
        events = lines[last:]
        if card:
            rnd = next(
                (m[1] for l in reversed(events) if (m := re.search(r" (\d+/\d+) ", l))),
                "—",
            )
            data = [
                ("最近回合", rnd),
                ("通关难度", sum("通关，点结算" in l for l in events)),
                ("胜利回合", sum(" 胜利 " in l for l in events)),
                ("挑战失败", sum("失败，重新挑战" in l or "单局结束，失败" in l for l in events)),
            ]
        else:
            # 日志只保留最近 400 行，循环领奖使用脚本确认的累计数。
            total = next((int(m[1]) for line in reversed(events)
                          if (m := re.search(r"已领取，累计 (\d+) 次", line))), None)
            data = [
                (key, sum(value in l for l in events))
                for key, value in [
                    ("完成配料", "下一步 1"),
                    ("控制火候", "控制火候"),
                    ("打发操作", "牛奶打发"),
                ]
            ]
            data.append(("累计领奖", total if total is not None else sum("已领取" in l for l in events)))
        for (t, n), (title, value) in zip(self.boxes, data):
            t.config(text=title)
            n.config(text=str(value) if events else "—")
        at_end = (
            not self.log.winfo_ismapped() or self.log.yview()[1] > 0.98 or not lines
        )
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        if not lines:
            self.log.insert("end", "\n   等待首次运行\n\n", "time")
            self.log.insert(
                "end",
                (
                    "   出牌、商店和回合结果会显示在这里。"
                    if card
                    else "   配料、火候和打发进度会显示在这里。"
                ),
                "time",
            )
        for ln in lines[-80:]:
            tm, tag, body, col = pretty(ln)
            self.log.insert("end", tm + "   ", "time")
            self.log.insert("end", tag + "   ", col)
            self.log.insert("end", body + "\n")
        self.log.config(state="disabled")
        if at_end:
            self.log.see("end")

    def tick(self):
        if self.first:
            try:
                with tempfile.TemporaryFile(dir=ROOT):
                    pass
                self.valid = True
            except OSError:
                self.valid = False
            self.first = False
        self.link = clicker_up() if game_status()[0] else False
        self.refresh()
        self.after(1200, self.tick)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # Traditional Chinese Windows (cp950) cannot print 简体: it crashed the card script
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if (
        mode == "selftest"
    ):  # SilverPalace.exe selftest: check every part loads and OCR works, touch nothing
        out = []
        try:
            sys.path.insert(0, str(ROOT))
            sys.path.insert(1, str(ROOT / "coffee"))
            import campaign, clicker, pilot, coffee, look  # noqa: F401
            from PIL import Image, ImageDraw, ImageFont

            im = Image.new("RGB", (400, 120), "white")
            try:
                font = ImageFont.truetype(
                    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc" if IS_LINUX else "msyh.ttc",
                    40,
                )
                sample = "竞秘成功 1234"
            except OSError:
                try:
                    font = ImageFont.truetype("arial.ttf", 40)
                except OSError:
                    font = ImageFont.load_default(size=40)
                sample = "Score 1234"
            ImageDraw.Draw(im).text(
                (20, 30),
                sample,
                fill="black",
                font=font,
            )
            p = os.path.join(os.environ.get("TEMP", "."), "sp_selftest.png")
            im.save(p)
            out.append("ocr: " + " | ".join(l["t"] for l in look.ocr(p)))
            out.append("backend: " + str(look._last_backend))
            if look._last_backend != "PP-OCRv6" or "1234" not in out[0]:
                raise RuntimeError("PP-OCRv6 selftest failed")
            out.append("ok")
        except Exception:
            import traceback

            out.append(traceback.format_exc())
        (Path(os.environ.get("TEMP", ".")) / "sp_selftest.txt").write_text(
            "\n".join(out), encoding="utf-8"
        )
        sys.exit()
    if mode in (
        "card",
        "coffee",
        "clicker",
    ):  # SilverPalace.exe <mode>: run one part without the window
        if sys.stdout is None:
            sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
        sys.path.insert(0, str(ROOT))
        sys.path.insert(1, str(ROOT / "coffee"))
        crash = ROOT / f"{mode}_error.txt"  # the window shows this in 运行记录 if the part dies
        crash.unlink(missing_ok=True)
        try:
            if mode == "card":
                import campaign

                campaign.main()
            elif mode == "clicker":
                import clicker

                clicker.main()
            else:
                import runpy

                sys.argv = [sys.argv[0]] + sys.argv[2:]
                runpy.run_module("coffee", run_name="__main__")
        except Exception:
            import traceback

            crash.write_text(traceback.format_exc(), encoding="utf-8")
            raise
    else:
        if "--preview" not in sys.argv and not elevate():  # not administrator: an elevated copy was started (or refused)
            sys.exit()
        _app_lock = None
        if IS_LINUX:
            import fcntl
            _app_lock = open(ROOT / "app.lock", "a+")
            try:
                fcntl.flock(_app_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                _app_lock.close()
                sys.exit()
        else:
            u = (
                ctypes.windll.user32
            )  # one window only: a second launch just brings the open one forward
            ctypes.windll.kernel32.CreateMutexW(None, False, "SilverPalaceAutoHelper")
            if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
                h = u.FindWindowW(None, "SilverPalace 自动助手")
                if h:
                    u.ShowWindow(h, 9)
                    u.SetForegroundWindow(h)
                sys.exit()
        try:
            App().mainloop()
        except Exception:
            import traceback

            (Path(tempfile.gettempdir()) / "sp_gui_error.txt").write_text(
                traceback.format_exc(), encoding="utf-8"
            )
            raise
        finally:
            if _app_lock is not None:
                _app_lock.close()
