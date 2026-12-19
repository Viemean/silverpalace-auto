"""SilverPalace Linux 抓帧与输入服务，仅监听 127.0.0.1:47321。

抓取后端与输入后端解耦，支持运行时通过 {"op":"set_backend",...} 切换：
- capture: vkcapture | pipewire（默认 vkcapture）
- input  : libei | uinput（默认 libei）
"""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

LOG = ROOT / "clicker.log"
BACKEND_CFG = ROOT / "backend.json"

CAPTURE_MODES = ("vkcapture", "pipewire")
INPUT_MODES = ("libei", "uinput")

_lock = threading.Lock()
_capture_mode = "vkcapture"
_input_mode = "libei"
_pw = None
_vk = None
_ei = None
_ui = None


def _log(msg: str) -> None:
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def load_backend_config() -> tuple[str, str]:
    cap = os.environ.get("SP_CAPTURE", "").strip().lower()
    inp = os.environ.get("SP_INPUT", "").strip().lower()
    if BACKEND_CFG.is_file():
        try:
            data = json.loads(BACKEND_CFG.read_text(encoding="utf-8"))
            if not cap:
                cap = str(data.get("capture", "vkcapture")).strip().lower()
            if not inp:
                inp = str(data.get("input", "libei")).strip().lower()
        except (OSError, ValueError):
            pass
    if cap not in CAPTURE_MODES:
        cap = "vkcapture"
    if inp not in INPUT_MODES:
        inp = "libei"
    return cap, inp


def save_backend_config(cap: str, inp: str) -> None:
    if cap not in CAPTURE_MODES or inp not in INPUT_MODES:
        return
    tmp = BACKEND_CFG.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"capture": cap, "input": inp}, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(BACKEND_CFG)


def _ensure_backends() -> None:
    global _pw, _vk, _ei, _ui
    with _lock:
        cap_mode, inp_mode = _capture_mode, _input_mode
    if _vk is None:
        from linux_vkcapture import VkCaptureServer

        _vk = VkCaptureServer(on_log=_log)
    if cap_mode == "vkcapture":
        _vk.start()
    else:
        _vk.stop()

    if _pw is None:
        from linux_pipewire import PipeWireCapture

        _pw = PipeWireCapture(on_log=_log)
    if cap_mode == "pipewire":
        _pw.start()
    else:
        _pw.stop()

    if _ei is None:
        from linux_libei import LibeiInput

        _ei = LibeiInput(on_log=_log)
    if inp_mode == "libei":
        _ei.start()
    else:
        _ei.stop()

    if _ui is None:
        from linux_uinput import UinputMouse

        _ui = UinputMouse()
    if inp_mode == "uinput":
        _ui.start()
    else:
        _ui.stop()


def _select_capture() -> tuple[str, object | None, dict]:
    _ensure_backends()
    assert _pw is not None and _vk is not None
    with _lock:
        mode = _capture_mode
    if mode == "pipewire":
        return "pipewire", _pw, _pw.status()
    vk_st = _vk.status()
    if not vk_st["connected"] and not vk_st.get("err"):
        vk_st = {**vk_st, "err": "未检测到 obs-vkcapture 帧（需游戏设置 OBS_VKCAPTURE=1）"}
    return "vkcapture", _vk, vk_st


def _select_input() -> tuple[str, object | None, dict]:
    _ensure_backends()
    assert _ei is not None and _ui is not None
    with _lock:
        mode = _input_mode
    if mode == "uinput":
        return "uinput", _ui, _ui.status()
    return "libei", _ei, _ei.status()


def _status_payload() -> dict:
    cap_name, _, cap_st = _select_capture()
    inp_name, _, inp_st = _select_input()
    assert _pw is not None and _vk is not None and _ei is not None and _ui is not None
    pw_st = _pw.status()
    vk_st = _vk.status()
    ei_st = _ei.status()
    ui_st = _ui.status()
    cap_avail = []
    if pw_st["connected"] or pw_st.get("available"):
        cap_avail.append("pipewire")
    if vk_st["connected"]:
        cap_avail.append("vkcapture")
    inp_avail = []
    if ei_st["connected"] or ei_st.get("available"):
        inp_avail.append("libei")
    if ui_st["connected"]:
        inp_avail.append("uinput")
    with _lock:
        cap_mode, inp_mode = _capture_mode, _input_mode
    box = dict(left=0, top=0, width=int(cap_st.get("width", 0)), height=int(cap_st.get("height", 0)))
    return dict(
        ok=True,
        fg=True,
        vk=bool(cap_st.get("connected")),
        ei=bool(inp_st.get("connected")),
        capture_mode=cap_mode,
        capture_backend=cap_name if cap_st.get("connected") else "none",
        capture_available=cap_avail,
        capture_err="" if cap_st.get("connected") else cap_st.get("err", ""),
        input_mode=inp_mode,
        input_backend=inp_name if inp_st.get("connected") else "none",
        input_available=inp_avail,
        input_err="" if inp_st.get("connected") else inp_st.get("err", ""),
        exe=cap_st.get("exe", ""),
        box=box,
        pos=inp_st.get("pos", [0, 0]),
    )


def handle(cmd: dict) -> dict:
    global _capture_mode, _input_mode
    op = cmd.get("op")
    if op == "set_backend":
        cap = str(cmd.get("capture", _capture_mode)).strip().lower()
        inp = str(cmd.get("input", _input_mode)).strip().lower()
        if cap not in CAPTURE_MODES or inp not in INPUT_MODES:
            return dict(ok=False, err=f"invalid backend: capture={cap} input={inp}")
        with _lock:
            _capture_mode = cap
            _input_mode = inp
        save_backend_config(cap, inp)
        _ensure_backends()
        _log(f"backend switched capture={cap} input={inp}")
        return _status_payload()

    if op == "ping":
        return _status_payload()
    if op == "quit":
        return dict(ok=True, quit=True)
    if op == "focus":
        return dict(ok=True, fg=True)

    cap_name, cap_obj, cap_st = _select_capture()
    if op == "frame":
        if cap_obj is None:
            return dict(ok=False, err=cap_st.get("err") or "no capture backend")
        return cap_obj.grab_png(mask_uid=True)
    if op == "raw_frame":
        if cap_obj is None:
            return dict(ok=False, err=cap_st.get("err") or "no capture backend")
        rgb = cap_obj.grab_rgb()
        if rgb is None:
            return dict(ok=False, err=f"no {cap_name} frame")
        h, w = rgb.shape[:2]
        hdr = b"RAW1" + w.to_bytes(4, "little") + h.to_bytes(4, "little")
        return dict(ok=True, w=w, h=h, data=hdr + rgb.tobytes())

    inp_name, inp_obj, inp_st = _select_input()
    input_ready = bool(inp_st.get("connected")) and inp_obj is not None
    if op == "key":
        if not input_ready:
            return dict(ok=False, err=inp_st.get("err") or "输入后端不可用")
        code = {"space": 57, "esc": 1}.get(str(cmd.get("key", "")).lower())
        if code is None:
            return dict(ok=False, err="unknown key")
        inp_obj.key(code, bool(cmd.get("down", True)))
        return dict(ok=True, sent=1, backend=inp_name)
    if op not in ("click", "move", "drag"):
        return dict(ok=False, err="unknown op")
    if not cap_st.get("connected") or (cap_st.get("width"), cap_st.get("height")) != (1920, 1080):
        return dict(ok=False, err=cap_st.get("err") or "游戏画面未就绪或分辨率不是 1920x1080")
    if not input_ready:
        return dict(ok=False, err=inp_st.get("err") or "输入后端不可用")
    for suffix in (("", "2") if op == "drag" else ("",)):
        if not (0 <= cmd["x" + suffix] < 1920 and 0 <= cmd["y" + suffix] < 1080):
            return dict(ok=False, err="outside game")
    x, y = int(cmd["x"]), int(cmd["y"])
    if op == "move":
        p = inp_obj.move(x, y)
    elif op == "click":
        p = inp_obj.click(x, y)
    else:
        p = inp_obj.drag(x, y, int(cmd["x2"]), int(cmd["y2"]))
    return dict(ok=True, sent=1, backend=inp_name, target=(x, y), pos=list(p))


def main() -> None:
    global _capture_mode, _input_mode
    _capture_mode, _input_mode = load_backend_config()
    _ensure_backends()
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 47321))
    s.listen(4)
    try:
        if LOG.exists() and LOG.stat().st_size > 2_000_000:
            LOG.replace(LOG.with_name(LOG.name + ".old"))
    except OSError:
        pass
    try:
        with LOG.open("a", encoding="utf-8") as log:
            log.write(f"start linux capture={_capture_mode} input={_input_mode}\n")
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
                    if not (r.get("ok") and ("fg" in r or data)):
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
        for obj in (_ei, _ui, _pw, _vk):
            if obj is not None:
                obj.stop()


if __name__ == "__main__":
    main()
