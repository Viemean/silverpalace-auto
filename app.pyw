"""SilverPalace 自动助手（Linux）— one window for both activities.

竞秘 · 红藤秘弈 : runs campaign.py (auto progression through difficulties and characters)
咖啡工坊         : runs coffee/coffee.py (日常营业, 日常·速刷 or 峰值营业)
"""

import fcntl, json, os, re, socket, subprocess, sys, time, tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
PY = Path(sys.executable)
CARD_LOG, COFFEE_DIR = ROOT / "auto.log", ROOT / "coffee"
BACKEND_CFG = ROOT / "backend.json"
CAPTURE_OPTIONS = [("vkcapture", "vkcapture"), ("pipewire", "PipeWire")]
INPUT_OPTIONS = [("libei", "libei"), ("uinput", "uinput")]
CAPTURE_LABELS = {v: k for k, v in CAPTURE_OPTIONS}
INPUT_LABELS = {v: k for k, v in INPUT_OPTIONS}


def load_backend_cfg():
    cap = os.environ.get("SP_CAPTURE", "").strip().lower()
    inp = os.environ.get("SP_INPUT", "").strip().lower()
    if BACKEND_CFG.is_file():
        try:
            d = json.loads(BACKEND_CFG.read_text(encoding="utf-8"))
            if not cap:
                cap = str(d.get("capture", "vkcapture")).strip().lower()
            if not inp:
                inp = str(d.get("input", "libei")).strip().lower()
        except (OSError, ValueError):
            pass
    if cap not in dict(CAPTURE_OPTIONS):
        cap = "vkcapture"
    if inp not in dict(INPUT_OPTIONS):
        inp = "libei"
    return cap, inp


def save_backend_cfg(cap, inp):
    tmp = BACKEND_CFG.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"capture": cap, "input": inp}, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(BACKEND_CFG)


def sub(mode):
    """Command line that runs one part."""
    return [
        str(PY),
        "-I",
        "-X",
        "utf8",
        str({"card": ROOT / "campaign.py", "clicker": ROOT / "clicker.py"}[mode]),
    ]


COFFEE_LOG = COFFEE_DIR / "coffee.log"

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
FONT = "Noto Sans CJK SC"


def font(size, bold=False, family=FONT):
    return (family, -size, "bold" if bold else "normal")


def label(parent, txt, size=14, color=TEXT, bold=False, **kw):
    return tk.Label(
        parent, text=txt, font=font(size, bold), fg=color, bg=parent["bg"], bd=0, **kw
    )


def clicker_cmd(cmd, timeout=0.6):
    try:
        with socket.create_connection(("127.0.0.1", 47321), timeout=timeout) as s:
            s.sendall(json.dumps(cmd).encode())
            return json.loads(s.recv(4096).decode())
    except (ValueError, OSError):
        return None


def clicker_ping():
    return clicker_cmd({"op": "ping"}, timeout=0.25)


def game_status():
    r = clicker_ping()
    if not r or not r.get("ok"):
        return False, "助手未启动"
    if not r.get("vk"):
        return False, r.get("capture_err") or "未检测到游戏画面"
    if not r.get("ei"):
        return False, r.get("input_err") or "输入后端未就绪"
    box = r.get("box") or {}
    w, h = int(box.get("width", 0)), int(box.get("height", 0))
    return (w, h) == (1920, 1080), f"{w} × {h}"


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
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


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
        self.rewards = tk.BooleanVar(value=True)
        self.log_key = None
        self.demo = "--preview" in sys.argv
        self.valid = False
        self.started, self.started_at = time.time(), time.strftime("%H:%M:%S")
        self.link = False
        self.last_watch = 0
        self.minsize(504, 680)
        self.geometry(self.place())
        self.protocol("WM_DELETE_WINDOW", self.close)
        cap_init, inp_init = load_backend_cfg()
        self.capture_label = tk.StringVar(value=dict(CAPTURE_OPTIONS)[cap_init])
        self.input_label = tk.StringVar(value=dict(INPUT_OPTIONS)[inp_init])
        self.last_ping = None
        png = ROOT / "icon_public.png"
        if png.exists():
            try:
                self._icon_img = tk.PhotoImage(file=str(png))
                self.iconphoto(True, self._icon_img)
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
        self.strategy_hint = label(self.strategy_row, "当前默认启用融合 E_s 策略", 14, MUTED)
        self.strategy_hint.pack(side="left")
        self.reward = tk.Checkbutton(
            self.settings,
            text="自动领奖",
            variable=self.rewards,
            command=self.refresh,
        )
        for c in [self.reward, *self.controls]:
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
        backend_row = row(main, top=10)
        label(backend_row, "抓取", 13, MUTED).pack(side="left")
        self.capture_menu = tk.OptionMenu(
            backend_row, self.capture_label, *[lbl for _, lbl in CAPTURE_OPTIONS],
            command=lambda _v: self.apply_backend(),
        )
        self.capture_menu.config(
            bg=CARD, fg=TEXT, activebackground=LINE, activeforeground=GOLD,
            font=font(13), bd=0, highlightthickness=0, indicatoron=True, cursor="hand2",
        )
        self.capture_menu["menu"].config(
            bg=CARD, fg=TEXT, activebackground=LINE, activeforeground=GOLD, font=font(13), bd=0,
        )
        self.capture_menu.pack(side="left", padx=(6, 14))
        label(backend_row, "输入", 13, MUTED).pack(side="left")
        self.input_menu = tk.OptionMenu(
            backend_row, self.input_label, *[lbl for _, lbl in INPUT_OPTIONS],
            command=lambda _v: self.apply_backend(),
        )
        self.input_menu.config(
            bg=CARD, fg=TEXT, activebackground=LINE, activeforeground=GOLD,
            font=font(13), bd=0, highlightthickness=0, indicatoron=True, cursor="hand2",
        )
        self.input_menu["menu"].config(
            bg=CARD, fg=TEXT, activebackground=LINE, activeforeground=GOLD, font=font(13), bd=0,
        )
        self.input_menu.pack(side="left", padx=(6, 10))
        self.backend_badge = label(backend_row, "未连接", 12, MUTED)
        self.backend_badge.pack(side="right")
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
        for name, cmd in [("打开日志", self.open_log), ("复制", self.copy_log), ("清除记录", self.clear_log)]:
            b = label(logrow, name, 13, GOLD, cursor="hand2")
            b.pack(side="right", padx=(15, 0))
            b.bind("<Button-1>", cmd)
        footer = tk.Frame(self, bg=PANEL)
        footer.pack(side="bottom", fill="x")
        self.foot = label(footer, "", 13, MUTED)
        self.foot.pack(side="left", padx=22, pady=10)
        self.hint = label(footer, "F7 开始  ·  F8 停止", 13, GOLD, True)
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
        if not self.demo:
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

    def apply_backend(self):
        cap = CAPTURE_LABELS.get(self.capture_label.get(), "vkcapture")
        inp = INPUT_LABELS.get(self.input_label.get(), "libei")
        try:
            save_backend_cfg(cap, inp)
        except OSError as e:
            self.toast(f"保存后端配置失败：{e}")
        if not self.demo and clicker_up():
            r = clicker_cmd({"op": "set_backend", "capture": cap, "input": inp}, timeout=2.0)
            if r and r.get("ok"):
                self.last_ping = r
                self.toast(f"已切换：{r.get('capture_backend')} + {r.get('input_backend')}")
            elif r:
                self.toast(f"切换失败：{r.get('err', '')}")
        self.refresh()

    def place(self):
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        right, bottom = sw, sh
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
        for c in (self.reward, self.reward_hint, *self.controls):
            c.pack_forget()
        for c in ([self.reward, self.reward_hint] if key == "card" else self.controls):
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

    def inspect(self, event=None):
        r = self.last_ping or clicker_ping() or {}
        ok, desc = game_status()
        cap_now = r.get("capture_backend", "none")
        inp_now = r.get("input_backend", "none")

        old = getattr(self, "_inspect_win", None)
        if old is not None and old.winfo_exists():
            old.destroy()
        win = tk.Toplevel(self)
        self._inspect_win = win
        win.title("使用说明与环境检查")
        win.configure(bg=BG)
        win.resizable(False, False)
        win.transient(self)

        body = tk.Frame(win, bg=BG, padx=22, pady=18)
        body.pack(fill="both", expand=True)

        status_lines = [
            ("游戏画面", f"{desc}   ✓" if ok else f"{desc}   （需 1920 × 1080）", GREEN if ok else GOLD),
            ("画面抓取", cap_now if r.get("vk") else "未就绪", GREEN if r.get("vk") else GOLD),
            ("按键鼠标", inp_now if r.get("ei") else "未就绪", GREEN if r.get("ei") else GOLD),
            ("后台服务", "已连接" if self.link else "未连接", GREEN if self.link else GOLD),
            ("写入权限", "正常" if self.valid else "目录不可写", GREEN if self.valid else RED),
        ]
        st_box = tk.Frame(body, bg=PANEL, padx=16, pady=12)
        st_box.pack(fill="x")
        for k, v, col in status_lines:
            row_f = tk.Frame(st_box, bg=PANEL)
            row_f.pack(fill="x", pady=2)
            label(row_f, k, 13, MUTED, width=9, anchor="w").pack(side="left")
            label(row_f, v, 13, col, anchor="w").pack(side="left", padx=(6, 0))
        for err_key in ("capture_err", "input_err"):
            if r.get(err_key):
                label(st_box, f"原因：{r[err_key]}", 12, GOLD, anchor="w", justify="left", wraplength=460).pack(fill="x", pady=(6, 0))

        label(body, "第 1 步：这样启动游戏（只用设置一次）", 14, GOLD, True, anchor="w").pack(fill="x", pady=(16, 6))
        step1 = tk.Frame(body, bg=PANEL, padx=16, pady=12)
        step1.pack(fill="x")
        label(step1, "Lutris 用户", 13, TEXT, True, anchor="w").pack(fill="x")
        label(step1, "1. 游戏设置 → 运行选项 → 开启 Gamescope，宽高都填 1920 × 1080", 12, MUTED, anchor="w").pack(fill="x", pady=(2, 0))
        label(step1, "2. 系统选项 → 环境变量 → 添加 OBS_VKCAPTURE = 1（需先安装 obs-vkcapture）", 12, MUTED, anchor="w").pack(fill="x", pady=(1, 0))
        label(step1, "   注：实测 dwproton-11.0-19 在 gamescope 下还需添加：", 12, MUTED, anchor="w").pack(fill="x", pady=(3, 0))
        label(step1, "   VKD3D_CONFIG = no_descriptor_heap  、  WINE_DISABLE_VULKAN_OPWR = 1", 11, GOLD, anchor="w").pack(fill="x", pady=(1, 0))

        steam_cmd = "gamescope -w 1920 -h 1080 -W 1920 -H 1080 -- env OBS_VKCAPTURE=1 VKD3D_CONFIG=no_descriptor_heap WINE_DISABLE_VULKAN_OPWR=1 %command%"
        label(step1, "Steam 启动项（整行复制粘贴）", 13, TEXT, True, anchor="w").pack(fill="x", pady=(10, 4))
        cmd_row = tk.Frame(step1, bg=CARD, padx=10, pady=6)
        cmd_row.pack(fill="x")
        cmd_entry = tk.Entry(
            cmd_row, bg=CARD, fg=TEXT, readonlybackground=CARD,
            font=font(11, False, "DejaVu Sans Mono"), bd=0, highlightthickness=0, width=48,
        )
        cmd_entry.insert(0, steam_cmd)
        cmd_entry.config(state="readonly")
        cmd_entry.pack(side="left", fill="x", expand=True)

        def copy_steam():
            self.clipboard_clear()
            self.clipboard_append(steam_cmd)
            self.toast("已复制 Steam 启动项")

        copy_lbl = label(cmd_row, "复制", 12, GOLD, True, cursor="hand2")
        copy_lbl.pack(side="right", padx=(8, 0))
        copy_lbl.bind("<Button-1>", lambda _e: copy_steam())

        label(body, "第 2 步：进入游戏页面并开始", 14, GOLD, True, anchor="w").pack(fill="x", pady=(14, 6))
        step2 = tk.Frame(body, bg=PANEL, padx=16, pady=10)
        step2.pack(fill="x")
        label(step2, "•  游戏语言选「简体中文」，画面分辨率 1920 × 1080", 12, TEXT, anchor="w").pack(fill="x", pady=1)
        label(step2, "•  竞秘：停在角色、选关或对局页面；咖啡：打开对应营业页", 12, TEXT, anchor="w").pack(fill="x", pady=1)
        label(step2, "•  点「开始」或按 F7 启动，按 F8 随时停止", 12, TEXT, anchor="w").pack(fill="x", pady=1)

        more_box = tk.Frame(body, bg=PANEL, padx=16, pady=10)
        label(more_box, "•  不想安装 obs-vkcapture：主界面「抓取」改选 PipeWire（无需环境变量）", 12, MUTED, anchor="w", justify="left", wraplength=540).pack(fill="x", pady=2)
        label(more_box, "•  不用 gamescope：主界面「输入」改选 uinput（需 /dev/uinput 读写权限）", 12, MUTED, anchor="w", justify="left", wraplength=540).pack(fill="x", pady=2)

        shown = {"v": False}
        btns = tk.Frame(body, bg=BG)
        btns.pack(fill="x", pady=(12, 0))
        toggle_lbl = label(btns, "更多方式 / 高级参数 ▸", 12, MUTED, cursor="hand2")
        toggle_lbl.pack(side="left", pady=6)

        def toggle_more(_e=None):
            shown["v"] = not shown["v"]
            if shown["v"]:
                more_box.pack(fill="x", pady=(8, 0), before=btns)
                toggle_lbl.config(text="收起高级参数 ▾")
            else:
                more_box.pack_forget()
                toggle_lbl.config(text="更多方式 / 高级参数 ▸")

        toggle_lbl.bind("<Button-1>", toggle_more)
        Button(btns, "知道了", win.destroy, True, w=96, height=36).pack(side="right")

    def lines(self):
        return tail(CARD_LOG if self.page == "card" else COFFEE_LOG)

    def open_log(self, event):
        path = CARD_LOG if self.page == "card" else COFFEE_LOG
        if path.is_file():
            subprocess.Popen(["xdg-open", str(path)])
        else:
            self.toast("首次运行后生成日志")

    def copy_log(self, event):
        lines = self.lines()
        if not lines:
            return self.toast("暂无可复制的记录")
        self.clipboard_clear()
        self.clipboard_append("\n".join(lines[-60:]))
        self.toast("已复制最近的记录")

    def clear_log(self, event):
        if self.demo:
            return self.toast("预览模式不会修改日志")
        path = CARD_LOG if self.page == "card" else COFFEE_LOG
        if not path.is_file() or path.stat().st_size == 0:
            return self.toast("暂无可清除的记录")
        try:
            with path.open("w", encoding="utf-8"):
                pass
        except OSError as e:
            return self.toast(f"清除失败：{e}")
        self.log_key = None
        self.refresh()
        self.toast("已清除运行记录")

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
            return
        why = self.crash_text("card")
        self.note(f"启动失败：竞秘脚本刚启动就退出了（代码 {proc.returncode}）。"
                  + (f"原因：{why}" if why else "请检查 pilot_run.txt 或环境依赖。"))

    def check_coffee(self, pos, deadline):
        """Wait up to ~40 s for coffee script flag or first log line."""
        if coffee_running() or self.log_size(COFFEE_LOG) != pos:
            return
        why = self.crash_text("coffee")
        if not why and time.monotonic() < deadline:
            self.after(4000, lambda: self.check_coffee(pos, deadline))
            return
        self.note("启动失败：咖啡脚本没有运行起来。"
                  + (f"原因：{why}" if why else "请检查 clicker.py 服务和 coffee_error.txt。"), coffee=True)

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
                    subprocess.Popen(
                        sub("clicker"),
                        cwd=str(ROOT),
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    self.toast("正在启动抓帧/输入助手…")
                    self.until = time.monotonic() + 18
                    self.after(350, self.wait_helper)
                    return
                self.launch_card()
            else:
                (COFFEE_DIR / "stop.flag").unlink(missing_ok=True)
                cmd = [str(PY), "-B", str(COFFEE_DIR / "coffee.py")]
                if self.mode.get() in ("peak", "fast"):
                    cmd.append(self.mode.get())
                subprocess.Popen(
                    cmd,
                    cwd=str(COFFEE_DIR),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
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
            self.note("启动失败：抓帧/输入助手 18 秒没有响应。"
                      + (f"原因：{why}" if why else "请检查端口 47321 是否被占用及 clicker.log。"))
        self.busy = False
        self.refresh()

    def launch_card(self):
        ok, desc = game_status()
        if not ok:
            return self.note(f"没有启动：游戏窗口 {desc}，需要画面 1920 × 1080 且不能最小化")
        if self.card_active() or coffee_running():
            return self.note("没有启动：已有任务在运行，请先停止")
        args = sub("card") + (["--rewards"] if self.rewards.get() else [])
        args.append("--enhanced")
        pos = self.log_size(CARD_LOG)
        with open(ROOT / "pilot_run.txt", "a", encoding="utf8") as out:
            self.proc = subprocess.Popen(
                args,
                cwd=str(ROOT),
                stdout=out,
                stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONIOENCODING": "utf-8:replace", "PYTHONUTF8": "1"},
            )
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
            mode = "自动领奖" if self.rewards.get() else "跳过领奖"
            caption = "逐关挑战，通关后切换角色"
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
        for c in [self.reward, self.capture_menu, self.input_menu, *self.controls]:
            c.config(state="disabled" if running or self.busy else "normal")
        r = self.last_ping or {}
        if r.get("ok"):
            cb, ib = r.get("capture_backend", "none"), r.get("input_backend", "none")
            self.backend_badge.config(
                text=f"{cb} + {ib}",
                fg=GREEN if (cb != "none" and ib != "none") else GOLD,
            )
        else:
            self.backend_badge.config(text="未连接", fg=MUTED)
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
        self.last_ping = clicker_ping()
        self.link = bool(self.last_ping and self.last_ping.get("ok"))
        self.refresh()
        self.after(1200, self.tick)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "selftest":
        out = []
        try:
            sys.path.insert(0, str(ROOT))
            sys.path.insert(1, str(ROOT / "coffee"))
            import campaign, clicker, pilot, coffee, look  # noqa: F401
            from PIL import Image, ImageDraw, ImageFont

            im = Image.new("RGB", (400, 120), "white")
            try:
                font = ImageFont.truetype("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", 40)
                sample = "竞秘成功 1234"
            except OSError:
                font = ImageFont.load_default(size=40)
                sample = "Score 1234"
            ImageDraw.Draw(im).text((20, 30), sample, fill="black", font=font)
            p = os.path.join(tempfile.gettempdir(), "sp_selftest.png")
            im.save(p)
            out.append("ocr: " + " | ".join(l["t"] for l in look.ocr(p)))
            out.append("backend: " + str(look._last_backend))
            if look._last_backend != "PP-OCRv6" or "1234" not in out[0]:
                raise RuntimeError("PP-OCRv6 selftest failed")
            out.append("ok")
        except Exception:
            import traceback

            out.append(traceback.format_exc())
        (Path(tempfile.gettempdir()) / "sp_selftest.txt").write_text("\n".join(out), encoding="utf-8")
        sys.exit()
    if mode in ("card", "coffee", "clicker"):
        if sys.stdout is None:
            sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
        sys.path.insert(0, str(ROOT))
        sys.path.insert(1, str(ROOT / "coffee"))
        crash = ROOT / f"{mode}_error.txt"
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
        _app_lock = open(ROOT / "app.lock", "a+")
        try:
            fcntl.flock(_app_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            _app_lock.close()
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
            _app_lock.close()
