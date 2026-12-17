"""Linux 端 obs-vkcapture DMA-BUF 捕获服务端。"""

from __future__ import annotations

import array
import errno
import fcntl
import io
import mmap
import os
import select
import socket
import struct
import threading
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw

ABSTRACT_SOCKET = b"\x00/com/obsproject/vkcapture"

CAPTURE_CLIENT_DATA_TYPE = 10
CAPTURE_TEXTURE_DATA_TYPE = 11

CLIENT_STRUCT = struct.Struct("<B48s79x")
TEXTURE_STRUCT = struct.Struct("<BBiii4i4iQIBI65x")
CONTROL_STRUCT = struct.Struct("<BBBB16s12x")

# <linux/dma-buf.h> 同步 ioctl 常量
DMA_BUF_IOCTL_SYNC = 0x40086200
DMA_BUF_SYNC_READ = 1 << 0
DMA_BUF_SYNC_START = 0 << 2
DMA_BUF_SYNC_END = 1 << 2
SYNC_START_READ = struct.pack("<Q", DMA_BUF_SYNC_START | DMA_BUF_SYNC_READ)
SYNC_END_READ = struct.pack("<Q", DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ)


def _fourcc(a: str, b: str, c: str, d: str) -> int:
    return ord(a) | (ord(b) << 8) | (ord(c) << 16) | (ord(d) << 24)


DRM_FORMAT_XRGB8888 = _fourcc("X", "R", "2", "4")
DRM_FORMAT_ARGB8888 = _fourcc("A", "R", "2", "4")
DRM_FORMAT_XBGR8888 = _fourcc("X", "B", "2", "4")
DRM_FORMAT_ABGR8888 = _fourcc("A", "B", "2", "4")


@dataclass
class _MappedFrame:
    fd: int
    mm: mmap.mmap
    width: int
    height: int
    fmt: int
    stride: int
    offset: int
    flip: bool
    exe: str

    def close(self) -> None:
        try:
            self.mm.close()
        except OSError:
            pass
        try:
            os.close(self.fd)
        except OSError:
            pass


def _dmabuf_sync(fd: int, payload: bytes) -> None:
    try:
        fcntl.ioctl(fd, DMA_BUF_IOCTL_SYNC, payload)
    except OSError as exc:
        if exc.errno not in (errno.ENOTTY, errno.EINVAL):
            raise


class VkCaptureServer:
    """监听 obs-vkcapture 抽象套接字并读取最新线性 DMA-BUF 帧。"""

    def __init__(self, socket_name: bytes = ABSTRACT_SOCKET, on_log=None) -> None:
        self._socket_name = socket_name
        self._on_log = on_log
        self._lock = threading.Lock()
        self._frames: dict[int, _MappedFrame] = {}
        self._next_cid = 0
        self._stop = threading.Event()
        self._server: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._last_error: str = ""

    def _select_frame_locked(self) -> Optional[_MappedFrame]:
        if not self._frames:
            return None
        preferred = [
            (cid, f)
            for cid, f in self._frames.items()
            if (f.width, f.height) == (1920, 1080)
        ]
        if preferred:
            return max(preferred, key=lambda item: item[0])[1]
        return self._frames[max(self._frames)]

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.setblocking(False)
        srv.bind(self._socket_name)
        srv.listen(8)
        self._server = srv
        self._thread = threading.Thread(target=self._serve_loop, name="vkcapture", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._server is not None:
            try:
                self._server.close()
            except OSError:
                pass
            self._server = None
        with self._lock:
            for f in self._frames.values():
                f.close()
            self._frames.clear()

    def status(self) -> dict:
        with self._lock:
            f = self._select_frame_locked()
            if f is None:
                return {"connected": False, "width": 0, "height": 0, "exe": "", "err": self._last_error}
            return {
                "connected": True,
                "width": f.width,
                "height": f.height,
                "exe": f.exe,
                "err": "",
            }

    def grab_rgb(self) -> Optional[np.ndarray]:
        with self._lock:
            f = self._select_frame_locked()
            if f is None:
                return None
            need = f.offset + f.stride * f.height
            if need > len(f.mm):
                return None
            _dmabuf_sync(f.fd, SYNC_START_READ)
            try:
                # 对显存 mmap 先做一次顺序整块拷贝到主机内存，避免花式索引触发逐字节 PCIe 读取
                buf = bytes(memoryview(f.mm)[f.offset : need])
            finally:
                _dmabuf_sync(f.fd, SYNC_END_READ)
            rows = np.frombuffer(buf, dtype=np.uint8).reshape(f.height, f.stride)
            pixels = rows[:, : f.width * 4].reshape(f.height, f.width, 4)
            if f.fmt in (DRM_FORMAT_XBGR8888, DRM_FORMAT_ABGR8888):
                rgb = cv2.cvtColor(pixels, cv2.COLOR_RGBA2RGB)
            else:
                rgb = cv2.cvtColor(pixels, cv2.COLOR_BGRA2RGB)
            if f.flip:
                rgb = np.ascontiguousarray(rgb[::-1])
            return rgb

    def grab_png(self, mask_uid: bool = True) -> dict:
        rgb = self.grab_rgb()
        if rgb is None:
            return {"ok": False, "err": "no obs-vkcapture frame"}
        h, w = rgb.shape[:2]
        im = Image.fromarray(rgb, mode="RGB")
        if mask_uid and h >= 45 and w >= 420:
            ImageDraw.Draw(im).rectangle((0, h - 45, 420, h), fill=(0, 0, 0))
        buf = io.BytesIO()
        im.save(buf, format="PNG", compress_level=1)
        return {"ok": True, "w": w, "h": h, "data": buf.getvalue()}

    def _serve_loop(self) -> None:
        assert self._server is not None
        while not self._stop.is_set():
            try:
                readable, _, _ = select.select([self._server], [], [], 0.25)
            except OSError:
                break
            if not readable:
                continue
            try:
                conn, _ = self._server.accept()
            except OSError:
                continue
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()

    def _handle_client(self, conn: socket.socket) -> None:
        with self._lock:
            self._next_cid += 1
            cid = self._next_cid
        exe = ""
        try:
            conn.settimeout(1.0)
            while not self._stop.is_set():
                try:
                    data, ancdata, _, _ = conn.recvmsg(4096, socket.CMSG_SPACE(4 * 4))
                except socket.timeout:
                    continue
                if not data:
                    break
                fds: list[int] = []
                for cmsg_level, cmsg_type, cmsg_data in ancdata:
                    if cmsg_level == socket.SOL_SOCKET and cmsg_type == socket.SCM_RIGHTS:
                        arr = array.array("i")
                        arr.frombytes(cmsg_data[: len(cmsg_data) - (len(cmsg_data) % arr.itemsize)])
                        fds.extend(arr)

                msg_type = data[0]
                if msg_type == CAPTURE_CLIENT_DATA_TYPE and len(data) >= CLIENT_STRUCT.size:
                    _, raw_exe = CLIENT_STRUCT.unpack_from(data, 0)
                    exe = raw_exe.split(b"\x00", 1)[0].decode("utf-8", "replace")
                    if self._on_log:
                        self._on_log(f"vkcapture client connected cid={cid} exe={exe!r}")
                    # no_modifiers=1 + linear=1 + map_host=1 走 HOST_CACHED 系统内存映射，避免 WC 显存读慢
                    ctrl = CONTROL_STRUCT.pack(1, 1, 1, 1, b"\x00" * 16)
                    conn.sendall(ctrl)
                    for fd in fds:
                        os.close(fd)
                elif msg_type == CAPTURE_TEXTURE_DATA_TYPE and len(data) >= TEXTURE_STRUCT.size:
                    unpacked = TEXTURE_STRUCT.unpack_from(data, 0)
                    _, nfd, width, height, fmt = unpacked[:5]
                    strides = unpacked[5:9]
                    offsets = unpacked[9:13]
                    flip = bool(unpacked[15])
                    if self._on_log:
                        self._on_log(
                            f"vkcapture texture cid={cid} exe={exe!r} {width}x{height} fmt={fmt:#x} nfd={nfd} fds={len(fds)} stride={strides[0]} offset={offsets[0]}"
                        )
                    if not fds or nfd < 1 or width <= 0 or height <= 0:
                        for fd in fds:
                            os.close(fd)
                        continue
                    main_fd = fds[0]
                    for extra in fds[1:]:
                        os.close(extra)
                    stride = strides[0] if strides[0] > 0 else width * 4
                    offset = max(0, offsets[0])
                    map_len = offset + stride * height
                    try:
                        mm = mmap.mmap(main_fd, map_len, mmap.MAP_SHARED, mmap.PROT_READ)
                    except OSError as exc:
                        self._last_error = f"mmap failed: {exc}"
                        if self._on_log:
                            self._on_log(f"vkcapture mmap error cid={cid}: {exc}")
                        os.close(main_fd)
                        continue
                    frame = _MappedFrame(
                        fd=main_fd,
                        mm=mm,
                        width=width,
                        height=height,
                        fmt=fmt,
                        stride=stride,
                        offset=offset,
                        flip=flip,
                        exe=exe,
                    )
                    with self._lock:
                        old = self._frames.get(cid)
                        if old is not None:
                            old.close()
                        self._frames[cid] = frame
                        self._last_error = ""
                else:
                    for fd in fds:
                        os.close(fd)
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass
            with self._lock:
                old = self._frames.pop(cid, None)
                if old is not None:
                    old.close()
