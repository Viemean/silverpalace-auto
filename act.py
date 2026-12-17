"""Send a command to the elevated clicker. Usage: act.py ping | click X Y | drag X Y X2 Y2 | move X Y | quit
X/Y are game client pixels (as printed by look.py in c(...))."""
import json, socket, sys
from pathlib import Path

IS_LINUX = sys.platform.startswith("linux")

def front():
    if IS_LINUX:
        return
    import ctypes, time; u = ctypes.windll.user32  # clicks are lost when another window covers the game
    h = u.FindWindowW(None, 'SilverPalace  ') or u.FindWindowW(None, 'SilverPalace')
    if h and u.GetForegroundWindow() != h:
        u.keybd_event(0x12, 0, 0, 0); u.keybd_event(0x12, 0, 2, 0); u.SetForegroundWindow(h); time.sleep(0.3)

def act(op, *a):
    if op in ('click','drag'):
        if Path(__file__).with_name("card.stop").exists(): raise SystemExit('F8')
        if not IS_LINUX:
            import ctypes
            if ctypes.windll.user32.GetAsyncKeyState(0x77)&0x8001: raise SystemExit('F8')
            import capture
            h=capture.find_window()
            if capture.u.IsIconic(h) or tuple(capture.client_rect(h)[k] for k in ('width','height'))!=(1920,1080): raise SystemExit('游戏最小化或尺寸改变')
    cmd = {'op': op}
    if len(a) >= 2: cmd.update(x=int(a[0]), y=int(a[1]))
    if len(a) >= 4: cmd.update(x2=int(a[2]), y2=int(a[3]))
    s = socket.create_connection(('127.0.0.1', 47321), timeout=10)
    s.sendall(json.dumps(cmd).encode())
    r = json.loads(s.recv(65536).decode()); s.close()
    if not r.get('ok'): raise SystemExit(str(r))
    return r

if __name__ == '__main__':
    print(json.dumps(act(*sys.argv[1:]), ensure_ascii=False))
