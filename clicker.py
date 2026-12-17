"""Elevated click helper for SilverPalace. Listens on 127.0.0.1:47321 only.
Accepts one JSON per connection: {"op":"click","x":cx,"y":cy} (game client px),
{"op":"drag","x":..,"y":..,"x2":..,"y2":..}, {"op":"ping"}, {"op":"quit"}.
Acts only while the SilverPalace window is in the foreground. Logs to clicker.log."""

import ctypes, json, os, socket, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import threading

IS_LINUX = sys.platform.startswith("linux")
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "clicker.log")

if not IS_LINUX:
    import ctypes.wintypes as wt
    import capture

    u = ctypes.windll.user32


    class MI(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("d", wt.DWORD),
            ("f", wt.DWORD),
            ("t", wt.DWORD),
            ("e", ctypes.c_size_t),
        ]


    class IN(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("mi", MI), ("pad", ctypes.c_byte * 8)]
else:
    wt = None
    u = None


def send(flags, dx=0, dy=0):  # same approach as the proven coffee.py
    u.mouse_event(flags, 0, 0, 0, 0)
    return 1


def pos():
    p = wt.POINT()
    u.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def move_to(x, y):
    u.SetCursorPos(int(round(x)), int(round(y)))
    time.sleep(0.065)
    q = pos()
    return int(abs(q[0] - round(x)) <= 5 and abs(q[1] - round(y)) <= 5)


def game():
    h = capture.find_window()
    fg = u.GetForegroundWindow() == h
    return h, capture.client_rect(h), fg


def shot(h):
    """Background capture: PrintWindow with full-content rendering works while the game is covered."""
    from PIL import Image

    g = ctypes.windll.gdi32
    r = wt.RECT()
    u.GetClientRect(h, ctypes.byref(r))
    W, H = r.right, r.bottom
    hdc = u.GetDC(h)
    mdc = g.CreateCompatibleDC(hdc)
    bmp = g.CreateCompatibleBitmap(hdc, W, H)
    g.SelectObject(mdc, bmp)
    ok = u.PrintWindow(h, mdc, 3)

    class BIH(ctypes.Structure):
        _fields_ = [
            ("biSize", wt.DWORD),
            ("biWidth", ctypes.c_long),
            ("biHeight", ctypes.c_long),
            ("biPlanes", wt.WORD),
            ("biBitCount", wt.WORD),
            ("biCompression", wt.DWORD),
            ("biSizeImage", wt.DWORD),
            ("a", ctypes.c_long),
            ("b", ctypes.c_long),
            ("c", wt.DWORD),
            ("d", wt.DWORD),
        ]

    bi = BIH(ctypes.sizeof(BIH), W, -H, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(W * H * 4)
    g.GetDIBits(mdc, bmp, 0, H, buf, ctypes.byref(bi), 0)
    g.DeleteObject(bmp)
    g.DeleteDC(mdc)
    u.ReleaseDC(h, hdc)
    im = Image.frombuffer("RGB", (W, H), buf, "raw", "BGRX", 0, 1)
    blank = im.getextrema() == ((0, 0), (0, 0), (0, 0))
    if ok and not blank:
        import io

        from PIL import ImageDraw

        im = im.copy()
        ImageDraw.Draw(im).rectangle((0, H - 45, 420, H), fill=(0, 0, 0))  # UID corner
        buf = io.BytesIO()
        im.save(buf, format="PNG", compress_level=1)
        return dict(ok=True, data=buf.getvalue())
    return dict(ok=bool(ok) and not blank, w=W, h=H, blank=blank)


_saved = {"hwnd": None, "pos": None, "t": 0.0}


def remember():
    """Called when we must steal focus: keep the user's window and cursor to give back later."""
    if _saved["hwnd"] is None:
        fg = u.GetForegroundWindow()
        t = ctypes.create_unicode_buffer(200)
        u.GetWindowTextW(fg, t, 200)
        if (
            t.value != "SilverPalace 自动助手"
        ):  # the user just pressed Start in our window: don't bounce back to it
            _saved["hwnd"] = fg
            _saved["pos"] = pos()
    touch()


def touch():
    _saved["t"] = time.time()


def _giveback():
    while True:
        time.sleep(0.3)
        if (
            _saved["hwnd"] and time.time() - _saved["t"] > 8
        ):  # only after a real pause, not between every move
            hw, p = _saved["hwnd"], _saved["pos"]
            _saved["hwnd"] = None
            try:
                u.SetCursorPos(*p)
                u.keybd_event(0x12, 0, 0, 0)
                u.SetForegroundWindow(hw)
                u.keybd_event(0x12, 0, 2, 0)
            except Exception:
                pass


if not IS_LINUX:
    threading.Thread(target=_giveback, daemon=True).start()


_linux_vk = None
_linux_uinput = None


def _log_linux(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def _ensure_linux_backends():
    global _linux_vk, _linux_uinput
    if _linux_vk is None:
        from linux_vkcapture import VkCaptureServer

        _linux_vk = VkCaptureServer(on_log=_log_linux)
        _linux_vk.start()
    if _linux_uinput is None:
        from linux_uinput import UinputMouse

        _linux_uinput = UinputMouse()
        _linux_uinput.start()


def _handle_linux(cmd):
    _ensure_linux_backends()
    op = cmd.get("op")
    vk = _linux_vk.status()
    ui = _linux_uinput.status()
    input_ready = bool(ui["connected"])

    box = dict(left=0, top=0, width=vk["width"], height=vk["height"])
    if op == "frame":
        return _linux_vk.grab_png(mask_uid=True)
    if op == "raw_frame":
        rgb = _linux_vk.grab_rgb()
        if rgb is None:
            return dict(ok=False, err="no obs-vkcapture frame")
        h, w = rgb.shape[:2]
        hdr = b"RAW1" + w.to_bytes(4, "little") + h.to_bytes(4, "little")
        return dict(ok=True, w=w, h=h, data=hdr + rgb.tobytes())
    if op == "ping":
        return dict(
            ok=True,
            fg=True,
            vk=vk["connected"],
            ei=input_ready,
            input_backend="uinput" if input_ready else "none",
            exe=vk["exe"],
            box=box,
            pos=ui["pos"],
        )
    if op == "quit":
        return dict(ok=True, quit=True)
    if op == "focus":
        return dict(ok=True, fg=True)
    if op == "key":
        if not input_ready:
            return dict(ok=False, err=ui["err"] or "/dev/uinput 不可用")
        code = {"space": 57, "esc": 1}.get(str(cmd.get("key", "")).lower())
        if code is None:
            return dict(ok=False, err="unknown key")
        _linux_uinput.key(code, bool(cmd.get("down", True)))
        return dict(ok=True, sent=1, backend="uinput")
    if op not in ("click", "move", "drag"):
        return dict(ok=False, err="unknown op")
    if not vk["connected"] or (vk["width"], vk["height"]) != (1920, 1080):
        return dict(ok=False, err="游戏未连接 obs-vkcapture 或分辨率不是 1920x1080")
    if not input_ready:
        return dict(ok=False, err=ui["err"] or "/dev/uinput 不可用")
    for suffix in (("", "2") if op == "drag" else ("",)):
        if not (0 <= cmd["x" + suffix] < 1920 and 0 <= cmd["y" + suffix] < 1080):
            return dict(ok=False, err="outside game")
    x, y = int(cmd["x"]), int(cmd["y"])
    if op == "move":
        p = _linux_uinput.move(x, y)
    elif op == "click":
        p = _linux_uinput.click(x, y)
    else:
        p = _linux_uinput.drag(x, y, int(cmd["x2"]), int(cmd["y2"]))
    return dict(ok=True, sent=1, backend="uinput", target=(x, y), pos=list(p))


def handle(cmd):
    if IS_LINUX:
        return _handle_linux(cmd)
    op = cmd.get("op")
    if op == "frame":
        return shot(capture.find_window())
    if op == "ping":
        h, box, fg = game()
        return dict(ok=True, fg=fg, box=box, pos=pos())
    if op == "quit":
        return dict(ok=True, quit=True)
    h, box, fg = game()
    if not fg:
        remember()
    elif op in ("click", "drag", "move"):
        touch()
    if not fg:  # bring the game forward (Alt tap lets SetForegroundWindow succeed)
        for _ in range(
            3
        ):  # Windows may refuse SetForegroundWindow: attach to the foreground thread and retry
            fgw = u.GetForegroundWindow()
            a = u.GetWindowThreadProcessId(fgw, None)
            b = ctypes.windll.kernel32.GetCurrentThreadId()
            u.AttachThreadInput(b, a, True)
            u.keybd_event(0x12, 0, 0, 0)
            if u.IsIconic(h):
                u.ShowWindow(
                    h, 9
                )  # only touch the game's show state when it really is minimized
            u.BringWindowToTop(h)
            u.SetForegroundWindow(h)
            u.keybd_event(0x12, 0, 2, 0)
            u.AttachThreadInput(b, a, False)
            time.sleep(0.3)
            h, box, fg = game()
            if fg:
                break
        if not fg:
            return dict(ok=False, err="游戏不在前台，切换失败，未操作")
    if op == "focus":
        return dict(ok=True, fg=True)
    if op not in ("click", "move", "drag") or (box["width"], box["height"]) != (
        1920,
        1080,
    ):
        return dict(ok=False, err="invalid mode or game size")
    for suffix in (("", "2") if op == "drag" else ("",)):
        if not (0 <= cmd["x" + suffix] < 1920 and 0 <= cmd["y" + suffix] < 1080):
            return dict(ok=False, err="outside game")
    sx, sy = box["left"] + cmd["x"], box["top"] + cmd["y"]
    n = (
        move_to(sx, sy) or move_to(sx, sy) or move_to(sx, sy)
    )  # the user's hand may nudge the mouse: try 3 times
    if not n:
        return dict(
            ok=False, err="鼠标没移到目标位置，未点击", target=(sx, sy), pos=pos()
        )
    if op == "click":
        time.sleep(0.08)
        n += send(0x2)
        time.sleep(0.06)
        n += send(0x4)
    elif op == "drag":
        ex, ey = box["left"] + cmd["x2"], box["top"] + cmd["y2"]
        time.sleep(0.08)
        n += send(0x2)
        for k in range(1, 13):
            time.sleep(0.03)
            move_to(sx + (ex - sx) * k / 12, sy + (ey - sy) * k / 12)
        time.sleep(0.15)
        n += send(0x4)
    elif op != "move":
        return dict(ok=False, err="unknown op")
    return dict(ok=n > 0, sent=n, target=(sx, sy), pos=pos())


def main():
    if IS_LINUX:
        _ensure_linux_backends()
    else:
        # Windows replaces a process's FIRST ShowWindow call with the show mode it was started with.
        # Started minimized, that first call would minimize the GAME, so spend it on a throwaway window.
        dummy = u.CreateWindowExW(
            0, "STATIC", "sp-clicker", 0, 0, 0, 0, 0, None, None, None, None
        )
        if dummy:
            u.ShowWindow(dummy, 0)
            u.DestroyWindow(dummy)
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 47321))
    s.listen(4)
    try:
        if os.path.getsize(LOG) > 2_000_000:
            os.replace(LOG, LOG + ".old")
    except OSError:
        pass
    try:
        with open(LOG, "a", encoding="utf-8") as log:
            if IS_LINUX:
                log.write("start linux=True backend=vkcapture+uinput\n")
            else:
                log.write(f"start admin={ctypes.windll.shell32.IsUserAnAdmin()}\n")
            log.flush()
            while True:
                c, _ = s.accept()
                with c:
                    c.settimeout(5)
                    try:
                        r = handle(json.loads(c.recv(4096).decode()))
                    except (Exception, SystemExit) as e:
                        r = dict(ok=False, err=str(e) if isinstance(e, SystemExit) else repr(e))
                    data = r.pop("data", None)
                    if not (r.get("ok") and ("fg" in r or data)):  # skip successful ping/frame
                        log.write(json.dumps(r, ensure_ascii=False) + "\n")
                        log.flush()
                    try:
                        c.sendall(data or json.dumps(r, ensure_ascii=False).encode())
                    except OSError:
                        continue
                    if r.get("quit"):
                        break
    finally:
        s.close()
        if IS_LINUX:
            if _linux_uinput is not None:
                _linux_uinput.stop()
            if _linux_vk is not None:
                _linux_vk.stop()


if __name__ == "__main__":
    main()
