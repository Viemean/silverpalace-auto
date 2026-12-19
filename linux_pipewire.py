"""Linux PipeWire 视频抓取后端（面向 gamescope Video/Source 节点）。"""

from __future__ import annotations

import io
import json
import os
import select
import shutil
import subprocess
import threading
import time
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw

TARGET_W = 1920
TARGET_H = 1080
FRAME_BYTES = TARGET_W * TARGET_H * 4


def find_gamescope_node(node_name: str = "gamescope") -> Optional[tuple[int, int, int]]:
    """通过 pw-dump 查找 gamescope Video/Source 节点，返回 (node_id, width, height)。"""
    try:
        raw = subprocess.check_output(["pw-dump"], text=True, timeout=3)
        objs = json.loads(raw)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    for obj in objs:
        if obj.get("type") != "PipeWire:Interface:Node":
            continue
        info = obj.get("info") or {}
        props = info.get("props") or {}
        if props.get("media.class") != "Video/Source":
            continue
        if props.get("node.name") != node_name:
            continue
        nid = obj.get("id")
        if not isinstance(nid, int):
            continue
        w, h = 0, 0
        for fmt in (info.get("params") or {}).get("EnumFormat") or []:
            size = fmt.get("size") or {}
            fw, fh = int(size.get("width", 0)), int(size.get("height", 0))
            if (fw, fh) == (TARGET_W, TARGET_H):
                w, h = fw, fh
                break
            if fw > 0 and fh > 0 and w == 0:
                w, h = fw, fh
        return nid, w, h
    return None


class PipeWireCapture:
    """持续读取 gamescope PipeWire 视频流并缓存最新帧（BGRx -> RGB）。"""

    def __init__(self, node_name: str = "gamescope", on_log=None) -> None:
        self._node_name = os.environ.get("SP_PW_NODE", node_name)
        self._on_log = on_log
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._proc: Optional[subprocess.Popen] = None
        self._latest_rgb: Optional[np.ndarray] = None
        self._latest_ts = 0.0
        self._node_id: Optional[int] = None
        self._width = 0
        self._height = 0
        self._err = ""
        self._last_probe = 0.0
        self._probe_cache: Optional[tuple[int, int, int]] = None

    def _log(self, msg: str) -> None:
        if self._on_log:
            self._on_log(msg)

    def start(self) -> None:
        if not shutil.which("gst-launch-1.0") or not shutil.which("pw-dump"):
            with self._lock:
                self._err = "缺少 gst-launch-1.0 或 pw-dump"
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_loop, name="pw-capture", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._kill_proc()
        t = self._thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)
        self._thread = None
        with self._lock:
            self._latest_rgb = None
            self._latest_ts = 0.0
            self._node_id = None
            self._width = 0
            self._height = 0

    def _kill_proc(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc is None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=1.0)
        except (OSError, subprocess.TimeoutExpired):
            try:
                proc.kill()
            except OSError:
                pass
        if proc.stdout:
            try:
                proc.stdout.close()
            except OSError:
                pass

    def probe(self) -> Optional[tuple[int, int, int]]:
        """带短缓存的 PipeWire 节点探测，避免 ping 高频调用 pw-dump。"""
        now = time.monotonic()
        with self._lock:
            if self._node_id is not None and self._latest_rgb is not None:
                return self._node_id, self._width, self._height
            if now - self._last_probe < 1.5:
                return self._probe_cache
        hit = find_gamescope_node(self._node_name)
        with self._lock:
            self._last_probe = now
            self._probe_cache = hit
        return hit

    def status(self) -> dict:
        with self._lock:
            has_frame = self._latest_rgb is not None
            w, h = self._width, self._height
            nid = self._node_id
            err = self._err
        if has_frame:
            return {
                "connected": True,
                "width": w,
                "height": h,
                "exe": f"{self._node_name}#{nid}",
                "err": "",
            }
        if not shutil.which("gst-launch-1.0") or not shutil.which("pw-dump"):
            return {"connected": False, "width": 0, "height": 0, "exe": "", "err": "缺少 gst-launch-1.0 或 pw-dump"}
        hit = self.probe()
        if hit is not None:
            pnid, pw, ph = hit
            return {
                "connected": False,
                "available": True,
                "width": pw,
                "height": ph,
                "exe": f"{self._node_name}#{pnid}",
                "err": err or "PipeWire 流连接中",
            }
        return {"connected": False, "available": False, "width": 0, "height": 0, "exe": "", "err": err or "未找到 gamescope PipeWire 视频源"}

    def wait_frame(self, timeout: float = 2.0) -> Optional[np.ndarray]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not self._stop.is_set():
            rgb = self.grab_rgb()
            if rgb is not None:
                return rgb
            time.sleep(0.05)
        return self.grab_rgb()

    def grab_rgb(self) -> Optional[np.ndarray]:
        with self._lock:
            if self._latest_rgb is None:
                return None
            return self._latest_rgb.copy()

    def grab_png(self, mask_uid: bool = True) -> dict:
        rgb = self.grab_rgb()
        if rgb is None:
            rgb = self.wait_frame(timeout=1.5)
        if rgb is None:
            return {"ok": False, "err": self.status()["err"] or "no PipeWire frame"}
        h, w = rgb.shape[:2]
        im = Image.fromarray(rgb, mode="RGB")
        if mask_uid and h >= 45 and w >= 420:
            ImageDraw.Draw(im).rectangle((0, h - 45, 420, h), fill=(0, 0, 0))
        buf = io.BytesIO()
        im.save(buf, format="PNG", compress_level=1)
        return {"ok": True, "w": w, "h": h, "data": buf.getvalue()}

    def _run_loop(self) -> None:
        while not self._stop.is_set():
            hit = find_gamescope_node(self._node_name)
            if hit is None:
                with self._lock:
                    self._node_id = None
                    self._latest_rgb = None
                    self._width = 0
                    self._height = 0
                    self._probe_cache = None
                    self._err = "未找到 gamescope PipeWire 视频源"
                self._stop.wait(1.0)
                continue
            nid, pw, ph = hit
            if (pw, ph) != (TARGET_W, TARGET_H) and pw > 0 and ph > 0:
                with self._lock:
                    self._node_id = nid
                    self._width = pw
                    self._height = ph
                    self._latest_rgb = None
                    self._err = f"PipeWire 分辨率是 {pw}x{ph}，需要 {TARGET_W}x{TARGET_H}"
                self._stop.wait(1.0)
                continue
            fps = int(os.environ.get("SP_PW_FPS", "10") or "0")
            cmd = [
                "gst-launch-1.0",
                "-q",
                "pipewiresrc",
                f"path={nid}",
                "do-timestamp=true",
                "!",
                f"video/x-raw,format=BGRx,width={TARGET_W},height={TARGET_H}",
            ]
            if fps > 0:
                cmd += [
                    "!",
                    "videorate",
                    "drop-only=true",
                    f"max-rate={fps}",
                    "!",
                    f"video/x-raw,framerate={fps}/1",
                ]
            cmd += ["!", "fdsink", "fd=1"]
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    bufsize=0,
                )
            except OSError as exc:
                with self._lock:
                    self._err = f"gst-launch-1.0 启动失败: {exc}"
                self._stop.wait(1.5)
                continue
            with self._lock:
                self._proc = proc
                self._node_id = nid
                self._width = TARGET_W
                self._height = TARGET_H
                self._err = ""
            self._log(f"pipewire connected node={self._node_name}#{nid} {TARGET_W}x{TARGET_H}")
            try:
                self._read_frames(proc)
            finally:
                self._kill_proc()
            if not self._stop.is_set():
                with self._lock:
                    self._latest_rgb = None
                    self._err = "PipeWire 流断开，正在重连"
                self._stop.wait(0.8)

    def _read_frames(self, proc: subprocess.Popen) -> None:
        assert proc.stdout is not None
        from linux_vkcapture import _UNPACK_BGRX

        fd = proc.stdout.fileno()
        raw_buf = np.empty(FRAME_BYTES, dtype=np.uint8)
        raw_mv = memoryview(raw_buf)
        bgrx_view = raw_buf.reshape(TARGET_H, TARGET_W, 4)
        # 双缓冲避免每帧重新分配 6.2MB RGB 数组
        rgb_bufs = (
            np.empty((TARGET_H, TARGET_W, 3), dtype=np.uint8),
            np.empty((TARGET_H, TARGET_W, 3), dtype=np.uint8),
        )
        write_idx = 0
        pos = 0
        stride = TARGET_W * 4
        while not self._stop.is_set():
            try:
                readable, _, _ = select.select([fd], [], [], 0.5)
            except OSError:
                return
            if not readable:
                if proc.poll() is not None:
                    return
                continue
            try:
                n = proc.stdout.readinto(raw_mv[pos:])
            except OSError:
                return
            if not n:
                return
            pos += n
            if pos < FRAME_BYTES:
                continue
            pos = 0
            out = rgb_bufs[write_idx]
            if _UNPACK_BGRX is not None:
                _UNPACK_BGRX(raw_buf.ctypes.data, stride, out.ctypes.data, TARGET_W, TARGET_H)
            else:
                cv2.cvtColor(bgrx_view, cv2.COLOR_BGRA2RGB, dst=out)
            with self._lock:
                self._latest_rgb = out
                self._latest_ts = time.monotonic()
                self._width = TARGET_W
                self._height = TARGET_H
                self._err = ""
            write_idx ^= 1
