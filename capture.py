"""Capture the SilverPalace window (client area) to a PNG. Read-only: never clicks or focuses."""
import json, socket, sys, time
from PIL import Image

IS_LINUX = sys.platform.startswith("linux")

if not IS_LINUX:
    import ctypes, ctypes.wintypes as wt
    import mss, mss.tools

    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    u = ctypes.windll.user32
else:
    class _LinuxUser32:
        IsIconic = staticmethod(lambda _h: 0)

    u = _LinuxUser32()


def _linux_ping():
    try:
        with socket.create_connection(('127.0.0.1', 47321), timeout=3) as s:
            s.sendall(b'{"op":"ping"}')
            return json.loads(s.recv(4096).decode())
    except OSError as e:
        raise SystemExit(f'点击/截屏服务 clicker.py 未运行（127.0.0.1:47321）：{e}')


def find_window(title='SilverPalace'):
    if IS_LINUX:
        r = _linux_ping()
        if not r.get('vk'):
            raise SystemExit('未检测到游戏画面（请确认游戏已设置 OBS_VKCAPTURE=1 且为 1920x1080）')
        return 1
    hits = []
    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        n = u.GetWindowTextLengthW(h)
        if n and u.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, b, n + 1)
            if b.value.strip() == title:
                c = ctypes.create_unicode_buffer(64); u.GetClassNameW(h, c, 64)
                if c.value not in ('CabinetWClass', 'ExploreWClass'): hits.append(h)  # not an Explorer folder window
        return True
    u.EnumWindows(cb, 0)
    if not hits: raise SystemExit('找不到 SilverPalace 窗口')
    return hits[0]


def client_rect(h):
    if IS_LINUX:
        r = _linux_ping()
        return r.get('box') or dict(left=0, top=0, width=0, height=0)
    r = wt.RECT(); u.GetClientRect(h, ctypes.byref(r))
    p = wt.POINT(0, 0); u.ClientToScreen(h, ctypes.byref(p))
    return dict(left=p.x, top=p.y, width=r.right, height=r.bottom)


def bg_shot(path):
    try:
        s = socket.create_connection(('127.0.0.1', 47321), timeout=5)
        with s, s.makefile('rb') as stream:
            s.sendall(json.dumps({'op':'frame'}).encode())
            data = stream.read(12000000)
        if not data.startswith(b'\x89PNG') or data[-8:-4] != b'IEND': return False
        with open(path,'wb') as out: out.write(data)
        return True
    except Exception:
        return False

SIZE = (1920, 1080)
SIZE_ERR = '分辨率异常'

def grab(path='shot.png', retries=3):
    for i in range(retries + 1):
        if i: time.sleep(.3)
        h = find_window()
        if not IS_LINUX and u.IsIconic(h): raise SystemExit('游戏窗口被最小化了')
        box = client_rect(h); size = (box['width'], box['height'])
        if size != SIZE: continue
        if not bg_shot(path):
            if IS_LINUX:
                raise SystemExit('无法通过 obs-vkcapture 获取游戏帧')
            with mss.mss() as s:
                img = s.grab(box)
                mss.tools.to_png(img.rgb, img.size, output=path)
        with Image.open(path) as im: size = im.size
        if size == SIZE: return path, box
    raise SystemExit(f'{SIZE_ERR}：游戏画面是 {size[0]}×{size[1]}，需要 1920×1080')

if __name__ == '__main__':
    print(grab(sys.argv[1] if len(sys.argv) > 1 else 'shot.png'))
