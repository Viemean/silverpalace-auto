"""Linux libei 输入后端（直连 gamescope-*-ei 套接字，不抢占宿主机光标）。"""

from __future__ import annotations

import ctypes
import glob
import os
import select
import threading
import time
from typing import Optional

# <linux/input-event-codes.h>
BTN_LEFT = 0x110

# <libei-1.0/libei.h> enum ei_device_capability
EI_DEVICE_CAP_POINTER = 1 << 0
EI_DEVICE_CAP_POINTER_ABSOLUTE = 1 << 1
EI_DEVICE_CAP_KEYBOARD = 1 << 2
EI_DEVICE_CAP_BUTTON = 1 << 5

# <libei-1.0/libei.h> enum ei_event_type
EI_EVENT_CONNECT = 1
EI_EVENT_DISCONNECT = 2
EI_EVENT_SEAT_ADDED = 3
EI_EVENT_SEAT_REMOVED = 4
EI_EVENT_DEVICE_ADDED = 5
EI_EVENT_DEVICE_REMOVED = 6
EI_EVENT_DEVICE_PAUSED = 7
EI_EVENT_DEVICE_RESUMED = 8


def find_gamescope_ei_socket() -> Optional[str]:
    env_sock = os.environ.get("GAMESCOPE_EI_SOCKET") or os.environ.get("SP_EI_SOCKET")
    if env_sock and os.path.exists(env_sock):
        return env_sock
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    candidates = sorted(glob.glob(os.path.join(runtime, "gamescope-*-ei")))
    if not candidates:
        return None
    # 优先选最近更新且存在的套接字
    candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return candidates[0]


def _load_libei() -> ctypes.CDLL:
    lib = ctypes.CDLL("libei.so.1")
    vp = ctypes.c_void_p

    lib.ei_new_sender.argtypes = [vp]
    lib.ei_new_sender.restype = vp
    lib.ei_unref.argtypes = [vp]
    lib.ei_unref.restype = vp
    lib.ei_configure_name.argtypes = [vp, ctypes.c_char_p]
    lib.ei_configure_name.restype = None
    lib.ei_setup_backend_socket.argtypes = [vp, ctypes.c_char_p]
    lib.ei_setup_backend_socket.restype = ctypes.c_int
    lib.ei_get_fd.argtypes = [vp]
    lib.ei_get_fd.restype = ctypes.c_int
    lib.ei_dispatch.argtypes = [vp]
    lib.ei_dispatch.restype = None
    lib.ei_get_event.argtypes = [vp]
    lib.ei_get_event.restype = vp
    lib.ei_event_unref.argtypes = [vp]
    lib.ei_event_unref.restype = vp
    lib.ei_event_get_type.argtypes = [vp]
    lib.ei_event_get_type.restype = ctypes.c_int
    lib.ei_event_get_seat.argtypes = [vp]
    lib.ei_event_get_seat.restype = vp
    lib.ei_event_get_device.argtypes = [vp]
    lib.ei_event_get_device.restype = vp
    lib.ei_seat_ref.argtypes = [vp]
    lib.ei_seat_ref.restype = vp
    lib.ei_seat_unref.argtypes = [vp]
    lib.ei_seat_unref.restype = vp
    # 可变参数函数：仅固定首参类型，末尾显式传 ctypes.c_void_p(0) 作为 sentinel
    lib.ei_seat_bind_capabilities.restype = None
    lib.ei_device_ref.argtypes = [vp]
    lib.ei_device_ref.restype = vp
    lib.ei_device_unref.argtypes = [vp]
    lib.ei_device_unref.restype = vp
    lib.ei_device_has_capability.argtypes = [vp, ctypes.c_int]
    lib.ei_device_has_capability.restype = ctypes.c_bool
    lib.ei_device_get_region.argtypes = [vp, ctypes.c_size_t]
    lib.ei_device_get_region.restype = vp
    lib.ei_region_get_x.argtypes = [vp]
    lib.ei_region_get_x.restype = ctypes.c_uint32
    lib.ei_region_get_y.argtypes = [vp]
    lib.ei_region_get_y.restype = ctypes.c_uint32
    lib.ei_region_get_width.argtypes = [vp]
    lib.ei_region_get_width.restype = ctypes.c_uint32
    lib.ei_region_get_height.argtypes = [vp]
    lib.ei_region_get_height.restype = ctypes.c_uint32
    lib.ei_device_start_emulating.argtypes = [vp, ctypes.c_uint32]
    lib.ei_device_start_emulating.restype = None
    lib.ei_device_stop_emulating.argtypes = [vp]
    lib.ei_device_stop_emulating.restype = None
    lib.ei_device_pointer_motion_absolute.argtypes = [vp, ctypes.c_double, ctypes.c_double]
    lib.ei_device_pointer_motion_absolute.restype = None
    lib.ei_device_button_button.argtypes = [vp, ctypes.c_uint32, ctypes.c_bool]
    lib.ei_device_button_button.restype = None
    lib.ei_device_keyboard_key.argtypes = [vp, ctypes.c_uint32, ctypes.c_bool]
    lib.ei_device_keyboard_key.restype = None
    lib.ei_device_frame.argtypes = [vp, ctypes.c_uint64]
    lib.ei_device_frame.restype = None
    lib.ei_now.argtypes = [vp]
    lib.ei_now.restype = ctypes.c_uint64
    return lib


class LibeiInput:
    """基于 libei sender 的 gamescope 绝对指针与按键注入后端。"""

    def __init__(self, on_log=None) -> None:
        self._on_log = on_log
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lib: Optional[ctypes.CDLL] = None
        self._ei: Optional[int] = None
        self._seat: Optional[int] = None
        self._ptr_dev: Optional[int] = None
        self._btn_dev: Optional[int] = None
        self._kbd_dev: Optional[int] = None
        self._resumed: set[int] = set()
        self._emulating: set[int] = set()
        self._region: tuple[int, int, int, int] = (0, 0, 1920, 1080)
        self._seq = 0
        self._sock_path = ""
        self._last_pos = (0, 0)
        self._err = ""

    def _log(self, msg: str) -> None:
        if self._on_log:
            self._on_log(msg)

    def start(self) -> None:
        if self._lib is None:
            try:
                self._lib = _load_libei()
            except OSError as exc:
                with self._lock:
                    self._err = f"无法加载 libei.so.1: {exc}"
                return
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_loop, name="libei-input", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        t = self._thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)
        self._thread = None
        self._teardown_locked()

    def _teardown_locked(self) -> None:
        lib = self._lib
        if lib is None:
            return
        for dev in list(self._emulating):
            try:
                lib.ei_device_stop_emulating(ctypes.c_void_p(dev))
            except Exception:
                pass
        self._emulating.clear()
        self._resumed.clear()
        for dev in (self._ptr_dev, self._btn_dev, self._kbd_dev):
            if dev:
                lib.ei_device_unref(ctypes.c_void_p(dev))
        self._ptr_dev = None
        self._btn_dev = None
        self._kbd_dev = None
        if self._seat:
            lib.ei_seat_unref(ctypes.c_void_p(self._seat))
            self._seat = None
        if self._ei:
            lib.ei_unref(ctypes.c_void_p(self._ei))
            self._ei = None

    def ready(self) -> bool:
        with self._lock:
            return bool(self._ptr_dev and self._btn_dev and self._ptr_dev in self._resumed)

    def status(self) -> dict:
        with self._lock:
            connected = bool(self._ptr_dev and self._btn_dev and self._ptr_dev in self._resumed)
            return {
                "connected": connected,
                "available": bool(find_gamescope_ei_socket()),
                "socket": self._sock_path,
                "region": list(self._region),
                "has_keyboard": bool(self._kbd_dev and self._kbd_dev in self._resumed),
                "pos": list(self._last_pos),
                "err": "" if connected else self._err,
            }

    def _run_loop(self) -> None:
        assert self._lib is not None
        lib = self._lib
        while not self._stop.is_set():
            sock = find_gamescope_ei_socket()
            if not sock:
                with self._lock:
                    self._sock_path = ""
                    self._err = "未找到 gamescope-*-ei 套接字"
                self._stop.wait(1.0)
                continue
            with self._lock:
                self._sock_path = sock
                ei = lib.ei_new_sender(None)
                if not ei:
                    self._err = "ei_new_sender 失败"
                    ei = None
                else:
                    lib.ei_configure_name(ctypes.c_void_p(ei), b"silverpalace-auto")
                    rc = lib.ei_setup_backend_socket(ctypes.c_void_p(ei), os.fsencode(sock))
                    if rc != 0:
                        lib.ei_unref(ctypes.c_void_p(ei))
                        self._err = f"libei 连接失败 ({sock}): {rc}"
                        ei = None
                    else:
                        self._ei = ei
                        self._err = "libei 握手中"
            if ei is None:
                self._stop.wait(1.0)
                continue
            self._log(f"libei connecting socket={sock}")
            fd = lib.ei_get_fd(ctypes.c_void_p(ei))
            disconnected = False
            while not self._stop.is_set() and not disconnected:
                try:
                    readable, _, _ = select.select([fd], [], [], 0.25)
                except (OSError, ValueError):
                    break
                if not readable:
                    continue
                with self._lock:
                    if not self._ei:
                        break
                    lib.ei_dispatch(ctypes.c_void_p(self._ei))
                    disconnected = self._drain_events_locked()
            with self._lock:
                self._teardown_locked()
                if not self._stop.is_set():
                    self._err = "libei 连接断开，正在重连"
            if not self._stop.is_set():
                self._stop.wait(0.8)

    def _drain_events_locked(self) -> bool:
        assert self._lib is not None and self._ei is not None
        lib = self._lib
        disconnected = False
        while True:
            ev = lib.ei_get_event(ctypes.c_void_p(self._ei))
            if not ev:
                break
            try:
                etype = lib.ei_event_get_type(ctypes.c_void_p(ev))
                if etype == EI_EVENT_DISCONNECT:
                    disconnected = True
                elif etype == EI_EVENT_SEAT_ADDED:
                    seat = lib.ei_event_get_seat(ctypes.c_void_p(ev))
                    if seat:
                        if self._seat:
                            lib.ei_seat_unref(ctypes.c_void_p(self._seat))
                        self._seat = lib.ei_seat_ref(ctypes.c_void_p(seat))
                        lib.ei_seat_bind_capabilities(
                            ctypes.c_void_p(self._seat),
                            ctypes.c_int(EI_DEVICE_CAP_POINTER_ABSOLUTE),
                            ctypes.c_int(EI_DEVICE_CAP_BUTTON),
                            ctypes.c_int(EI_DEVICE_CAP_KEYBOARD),
                            ctypes.c_void_p(0),
                        )
                elif etype == EI_EVENT_DEVICE_ADDED:
                    dev = lib.ei_event_get_device(ctypes.c_void_p(ev))
                    if dev:
                        if lib.ei_device_has_capability(ctypes.c_void_p(dev), EI_DEVICE_CAP_POINTER_ABSOLUTE):
                            if self._ptr_dev:
                                lib.ei_device_unref(ctypes.c_void_p(self._ptr_dev))
                            self._ptr_dev = lib.ei_device_ref(ctypes.c_void_p(dev))
                            reg = lib.ei_device_get_region(ctypes.c_void_p(dev), 0)
                            if reg:
                                self._region = (
                                    int(lib.ei_region_get_x(ctypes.c_void_p(reg))),
                                    int(lib.ei_region_get_y(ctypes.c_void_p(reg))),
                                    max(1, int(lib.ei_region_get_width(ctypes.c_void_p(reg)))),
                                    max(1, int(lib.ei_region_get_height(ctypes.c_void_p(reg)))),
                                )
                        if lib.ei_device_has_capability(ctypes.c_void_p(dev), EI_DEVICE_CAP_BUTTON):
                            if self._btn_dev:
                                lib.ei_device_unref(ctypes.c_void_p(self._btn_dev))
                            self._btn_dev = lib.ei_device_ref(ctypes.c_void_p(dev))
                        if lib.ei_device_has_capability(ctypes.c_void_p(dev), EI_DEVICE_CAP_KEYBOARD):
                            if self._kbd_dev:
                                lib.ei_device_unref(ctypes.c_void_p(self._kbd_dev))
                            self._kbd_dev = lib.ei_device_ref(ctypes.c_void_p(dev))
                elif etype == EI_EVENT_DEVICE_RESUMED:
                    dev = lib.ei_event_get_device(ctypes.c_void_p(ev))
                    if dev:
                        self._resumed.add(dev)
                        if dev not in self._emulating:
                            self._seq += 1
                            lib.ei_device_start_emulating(ctypes.c_void_p(dev), self._seq)
                            self._emulating.add(dev)
                        if self._ptr_dev and self._btn_dev and self._ptr_dev in self._resumed:
                            self._err = ""
                            self._log(f"libei ready region={self._region}")
                elif etype == EI_EVENT_DEVICE_PAUSED:
                    dev = lib.ei_event_get_device(ctypes.c_void_p(ev))
                    if dev:
                        self._resumed.discard(dev)
                        self._emulating.discard(dev)
                elif etype == EI_EVENT_DEVICE_REMOVED:
                    dev = lib.ei_event_get_device(ctypes.c_void_p(ev))
                    if dev:
                        self._resumed.discard(dev)
                        self._emulating.discard(dev)
                        for attr in ("_ptr_dev", "_btn_dev", "_kbd_dev"):
                            if getattr(self, attr) == dev:
                                lib.ei_device_unref(ctypes.c_void_p(dev))
                                setattr(self, attr, None)
            finally:
                lib.ei_event_unref(ctypes.c_void_p(ev))
        return disconnected

    def _map_coords(self, x: float, y: float, ref_w: int = 1920, ref_h: int = 1080) -> tuple[float, float]:
        rx, ry, rw, rh = self._region
        # gamescope EIS 将 region 设为 INT32_MAX 占位，但 wlserver_mousewarp 直接使用逻辑像素坐标
        if rw >= 100_000 or rh >= 100_000:
            sx = max(0.0, min(float(ref_w - 1), float(x)))
            sy = max(0.0, min(float(ref_h - 1), float(y)))
            return sx, sy
        sx = rx + float(x) * rw / ref_w
        sy = ry + float(y) * rh / ref_h
        sx = max(rx, min(rx + rw - 1, sx))
        sy = max(ry, min(ry + rh - 1, sy))
        return sx, sy

    def _frame_locked(self, dev: int) -> None:
        assert self._lib is not None and self._ei is not None
        now = self._lib.ei_now(ctypes.c_void_p(self._ei))
        self._lib.ei_device_frame(ctypes.c_void_p(dev), now)

    def _move_locked(self, x: float, y: float) -> None:
        assert self._lib is not None
        if not self._ptr_dev or self._ptr_dev not in self._resumed:
            raise RuntimeError(self._err or "libei 未就绪")
        sx, sy = self._map_coords(x, y)
        self._lib.ei_device_pointer_motion_absolute(ctypes.c_void_p(self._ptr_dev), sx, sy)
        self._frame_locked(self._ptr_dev)
        self._last_pos = (int(round(sx)), int(round(sy)))

    def _button_locked(self, pressed: bool) -> None:
        assert self._lib is not None
        if not self._btn_dev or self._btn_dev not in self._resumed:
            raise RuntimeError(self._err or "libei 按钮设备未就绪")
        self._lib.ei_device_button_button(ctypes.c_void_p(self._btn_dev), BTN_LEFT, bool(pressed))
        self._frame_locked(self._btn_dev)

    def key(self, code: int, pressed: bool) -> None:
        with self._lock:
            assert self._lib is not None
            if not self._kbd_dev or self._kbd_dev not in self._resumed:
                raise RuntimeError(self._err or "libei 键盘设备未就绪")
            self._lib.ei_device_keyboard_key(ctypes.c_void_p(self._kbd_dev), int(code), bool(pressed))
            self._frame_locked(self._kbd_dev)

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
