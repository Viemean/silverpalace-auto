"""Capture the SilverPalace frame from clicker.py (127.0.0.1:47321). Read-only: never clicks or focuses."""

import json
import socket
import sys
import time
from PIL import Image

SIZE = (1920, 1080)
SIZE_ERR = "分辨率异常"


def _ping():
    try:
        with socket.create_connection(("127.0.0.1", 47321), timeout=3) as s:
            s.sendall(b'{"op":"ping"}')
            return json.loads(s.recv(4096).decode())
    except OSError as e:
        raise SystemExit(f"点击/截屏服务 clicker.py 未运行（127.0.0.1:47321）：{e}")


def find_window(title="SilverPalace"):
    r = _ping()
    if not r.get("vk"):
        why = r.get("capture_err") or "请确认 gamescope PipeWire 或 OBS_VKCAPTURE=1 已就绪且为 1920x1080"
        raise SystemExit(f"未检测到游戏画面（{why}）")
    return 1


def client_rect(h):
    r = _ping()
    return r.get("box") or dict(left=0, top=0, width=0, height=0)


def bg_shot(path):
    try:
        s = socket.create_connection(("127.0.0.1", 47321), timeout=5)
        with s, s.makefile("rb") as stream:
            s.sendall(json.dumps({"op": "frame"}).encode())
            data = stream.read(12000000)
        if not data.startswith(b"\x89PNG") or data[-8:-4] != b"IEND":
            return False
        with open(path, "wb") as out:
            out.write(data)
        return True
    except Exception:
        return False


def grab(path="shot.png", retries=3):
    size = (0, 0)
    for i in range(retries + 1):
        if i:
            time.sleep(0.3)
        h = find_window()
        box = client_rect(h)
        size = (box["width"], box["height"])
        if size != SIZE:
            continue
        if not bg_shot(path):
            raise SystemExit("无法通过 clicker.py 获取游戏帧")
        with Image.open(path) as im:
            size = im.size
        if size == SIZE:
            return path, box
    raise SystemExit(f"{SIZE_ERR}：游戏画面是 {size[0]}×{size[1]}，需要 1920×1080")


if __name__ == "__main__":
    print(grab(sys.argv[1] if len(sys.argv) > 1 else "shot.png"))
