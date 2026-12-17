"""Linux /dev/uinput 绝对指针虚拟鼠标，配合 xwininfo 定位裸跑游戏窗口。"""

from __future__ import annotations

import fcntl
import glob
import os
import re
import select
import struct
import subprocess
import threading
import time
from typing import Callable, Optional

# <linux/input-event-codes.h>
EV_SYN = 0x00
EV_KEY = 0x01
EV_ABS = 0x03
SYN_REPORT = 0x00
BTN_LEFT = 0x110
ABS_X = 0x00
ABS_Y = 0x01
KEY_ESC = 1
KEY_SPACE = 57
KEY_F7 = 65
KEY_F8 = 66

# <linux/uinput.h>
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502
UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_SET_ABSBIT = 0x40045567
UI_DEV_SETUP = 0x405C5503
UI_ABS_SETUP = 0x401C5504
BUS_USB = 0x03

# struct input_event (64-bit Linux: tv_sec, tv_usec, type, code, value)
EVENT_STRUCT = struct.Struct("@llHHi")
# struct uinput_setup { struct input_id id; char name[80]; __u32 ff_effects_max; }
DEV_SETUP_STRUCT = struct.Struct("=HHHH80sI")
# struct uinput_abs_setup { __u16 code; struct input_absinfo absinfo; }
ABS_SETUP_STRUCT = struct.Struct("=Hxxiiiiii")

_WIN_RE = re.compile(
    r'0x[0-9a-fA-F]+\s+"([^"]*SilverPalace[^"]*)":\s*\([^)]*\)\s+(\d+)x(\d+)\+(-?\d+)\+(-?\d+)\s+\+(-?\d+)\+(-?\d+)'
)


def _root_screen_size() -> tuple[int, int]:
    try:
        out = subprocess.check_output(["xwininfo", "-root"], text=True, timeout=2)
        mw = re.search(r"Width:\s*(\d+)", out)
        mh = re.search(r"Height:\s*(\d+)", out)
        if mw and mh:
            return int(mw.group(1)), int(mh.group(1))
    except (OSError, subprocess.SubprocessError):
        pass
    return 2560, 1440


def find_game_window_rect() -> Optional[tuple[int, int, int, int]]:
    """返回 (left, top, width, height)，未找到返回 None。"""
    try:
        out = subprocess.check_output(["xwininfo", "-root", "-tree"], text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    best: Optional[tuple[int, int, int, int]] = None
    for m in _WIN_RE.finditer(out):
        title, w, h, _, _, abs_x, abs_y = m.groups()
        if "自动助手" in title or "Launcher" in title:
            continue
        wi, hi = int(w), int(h)
        if wi >= 800 and hi >= 450:
            if best is None or wi * hi > best[2] * best[3]:
                best = (int(abs_x), int(abs_y), wi, hi)
    return best


class UinputMouse:
    """基于 /dev/uinput 的绝对坐标虚拟鼠标。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._fd: Optional[int] = None
        self._screen_w = 2560
        self._screen_h = 1440
        self._last_pos = (0, 0)
        self._err = ""

    def start(self) -> None:
        with self._lock:
            if self._fd is not None:
                return
            if not os.access("/dev/uinput", os.R_OK | os.W_OK):
                self._err = "/dev/uinput 无读写权限"
                return
            sw, sh = _root_screen_size()
            fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
            try:
                fcntl.ioctl(fd, UI_SET_EVBIT, EV_KEY)
                fcntl.ioctl(fd, UI_SET_KEYBIT, BTN_LEFT)
                fcntl.ioctl(fd, UI_SET_KEYBIT, KEY_SPACE)
                fcntl.ioctl(fd, UI_SET_KEYBIT, KEY_ESC)
                fcntl.ioctl(fd, UI_SET_EVBIT, EV_ABS)
                fcntl.ioctl(fd, UI_SET_ABSBIT, ABS_X)
                fcntl.ioctl(fd, UI_SET_ABSBIT, ABS_Y)

                fcntl.ioctl(fd, UI_ABS_SETUP, ABS_SETUP_STRUCT.pack(ABS_X, 0, 0, sw - 1, 0, 0, 0))
                fcntl.ioctl(fd, UI_ABS_SETUP, ABS_SETUP_STRUCT.pack(ABS_Y, 0, 0, sh - 1, 0, 0, 0))

                name = b"silverpalace-uinput-mouse".ljust(80, b"\x00")
                fcntl.ioctl(fd, UI_DEV_SETUP, DEV_SETUP_STRUCT.pack(BUS_USB, 0x1234, 0x5678, 1, name, 0))
                fcntl.ioctl(fd, UI_DEV_CREATE)
                self._fd = fd
                self._screen_w = sw
                self._screen_h = sh
                self._err = ""
            except OSError as exc:
                os.close(fd)
                self._err = f"uinput 初始化失败: {exc}"

    def stop(self) -> None:
        with self._lock:
            if self._fd is not None:
                try:
                    fcntl.ioctl(self._fd, UI_DEV_DESTROY)
                except OSError:
                    pass
                try:
                    os.close(self._fd)
                except OSError:
                    pass
                self._fd = None

    def ready(self) -> bool:
        with self._lock:
            return self._fd is not None

    def status(self) -> dict:
        with self._lock:
            return {
                "connected": self._fd is not None,
                "screen": [self._screen_w, self._screen_h],
                "pos": list(self._last_pos),
                "err": self._err,
            }

    def _emit_locked(self, ev_type: int, code: int, value: int) -> None:
        assert self._fd is not None
        os.write(self._fd, EVENT_STRUCT.pack(0, 0, ev_type, code, value))

    def _move_locked(self, x: float, y: float, ref_w: int = 1920, ref_h: int = 1080) -> None:
        if self._fd is None:
            raise RuntimeError(self._err or "uinput 未就绪")
        rect = find_game_window_rect()
        if rect is None:
            raise RuntimeError("未找到 SilverPalace 游戏窗口")
        wx, wy, ww, wh = rect
        sx = int(round(wx + float(x) * ww / ref_w))
        sy = int(round(wy + float(y) * wh / ref_h))
        sx = max(0, min(self._screen_w - 1, sx))
        sy = max(0, min(self._screen_h - 1, sy))
        self._emit_locked(EV_ABS, ABS_X, sx)
        self._emit_locked(EV_ABS, ABS_Y, sy)
        self._emit_locked(EV_SYN, SYN_REPORT, 0)
        self._last_pos = (sx, sy)

    def _button_locked(self, pressed: bool) -> None:
        self._emit_locked(EV_KEY, BTN_LEFT, 1 if pressed else 0)
        self._emit_locked(EV_SYN, SYN_REPORT, 0)

    def key(self, code: int, pressed: bool) -> None:
        with self._lock:
            if self._fd is None:
                raise RuntimeError(self._err or "uinput 未就绪")
            self._emit_locked(EV_KEY, code, 1 if pressed else 0)
            self._emit_locked(EV_SYN, SYN_REPORT, 0)

    def move(self, x: float, y: float) -> tuple[int, int]:
        with self._lock:
            self._move_locked(x, y)
            return self._last_pos

    def click(self, x: float, y: float) -> tuple[int, int]:
        with self._lock:
            self._move_locked(x, y)
        time.sleep(0.08)
        with self._lock:
            self._button_locked(True)
        time.sleep(0.06)
        with self._lock:
            self._button_locked(False)
        return self._last_pos

    def drag(self, x: float, y: float, x2: float, y2: float) -> tuple[int, int]:
        with self._lock:
            self._move_locked(x, y)
        time.sleep(0.08)
        with self._lock:
            self._button_locked(True)
        try:
            for k in range(1, 13):
                time.sleep(0.03)
                with self._lock:
                    self._move_locked(x + (x2 - x) * k / 12.0, y + (y2 - y) * k / 12.0)
            time.sleep(0.15)
        finally:
            with self._lock:
                self._button_locked(False)
        return self._last_pos


class GlobalHotkeyListener:
    """监听 /dev/input 键盘设备，实现全局快捷键回调（无需焦点与第三方库）。"""

    def __init__(self, bindings: dict[int, Callable[[], None]], debounce: float = 0.4) -> None:
        self._bindings = dict(bindings)
        self._debounce = debounce
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_fire: dict[int, float] = {}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="linux-hotkeys", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _discover_keyboard_paths(self) -> set[str]:
        paths: set[str] = set()
        try:
            txt = open("/proc/bus/input/devices", encoding="utf-8", errors="ignore").read()
            for blk in txt.strip().split("\n\n"):
                handlers = ""
                for line in blk.splitlines():
                    if line.startswith("H: "):
                        handlers = line
                        break
                if "kbd" not in handlers:
                    continue
                for m in re.finditer(r"\bevent(\d+)\b", handlers):
                    p = f"/dev/input/event{m.group(1)}"
                    if os.access(p, os.R_OK):
                        paths.add(p)
        except OSError:
            pass
        for link in glob.glob("/dev/input/by-path/*-event-kbd"):
            real = os.path.realpath(link)
            if os.access(real, os.R_OK):
                paths.add(real)
        return paths

    def _open_keyboards(self) -> dict[int, str]:
        fds: dict[int, str] = {}
        for p in sorted(self._discover_keyboard_paths()):
            try:
                fds[os.open(p, os.O_RDONLY | os.O_NONBLOCK)] = p
            except OSError:
                pass
        return fds

    def _loop(self) -> None:
        ev_size = EVENT_STRUCT.size
        fds = self._open_keyboards()
        last_scan = time.monotonic()
        try:
            while not self._stop.is_set():
                now = time.monotonic()
                if not fds or now - last_scan > 5.0:
                    cur_paths = set(fds.values())
                    for p in self._discover_keyboard_paths():
                        if p not in cur_paths:
                            try:
                                fds[os.open(p, os.O_RDONLY | os.O_NONBLOCK)] = p
                            except OSError:
                                pass
                    last_scan = now
                if not fds:
                    self._stop.wait(1.0)
                    continue
                try:
                    readable, _, _ = select.select(list(fds.keys()), [], [], 0.25)
                except OSError:
                    for fd in list(fds.keys()):
                        try:
                            os.close(fd)
                        except OSError:
                            pass
                    fds = self._open_keyboards()
                    continue
                for fd in readable:
                    try:
                        raw = os.read(fd, ev_size * 16)
                    except OSError:
                        try:
                            os.close(fd)
                        except OSError:
                            pass
                        fds.pop(fd, None)
                        continue
                    for off in range(0, len(raw) - (len(raw) % ev_size), ev_size):
                        _, _, ev_type, code, value = EVENT_STRUCT.unpack_from(raw, off)
                        if ev_type == EV_KEY and value == 1 and code in self._bindings:
                            t = time.monotonic()
                            if t - self._last_fire.get(code, 0.0) >= self._debounce:
                                self._last_fire[code] = t
                                try:
                                    self._bindings[code]()
                                except Exception:
                                    pass
        finally:
            for fd in fds:
                try:
                    os.close(fd)
                except OSError:
                    pass
