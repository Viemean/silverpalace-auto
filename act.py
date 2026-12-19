"""Send a command to clicker.py (127.0.0.1:47321). Usage: act.py ping | click X Y | drag X Y X2 Y2 | move X Y | quit
X/Y are game client pixels (as printed by look.py in c(...))."""
import json, socket, sys
from pathlib import Path


def front():
    return


def act(op, *a):
    if op in ('click', 'drag'):
        if Path(__file__).with_name("card.stop").exists():
            raise SystemExit('F8')
    cmd = {'op': op}
    if len(a) >= 2:
        cmd.update(x=int(a[0]), y=int(a[1]))
    if len(a) >= 4:
        cmd.update(x2=int(a[2]), y2=int(a[3]))
    s = socket.create_connection(('127.0.0.1', 47321), timeout=10)
    s.sendall(json.dumps(cmd).encode())
    r = json.loads(s.recv(65536).decode())
    s.close()
    if not r.get('ok'):
        raise SystemExit(str(r))
    return r


if __name__ == '__main__':
    print(json.dumps(act(*sys.argv[1:]), ensure_ascii=False))
