"""局域网只读监控服务：从 clicker.py 拉取画面，经 NVIDIA NVENC 硬件编码输出 MSE fMP4 实时流。"""

from __future__ import annotations

import argparse
import http.server
import json
import os
import shutil
import socket
import socketserver
import subprocess
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CARD_LOG = ROOT / "auto.log"
COFFEE_LOG = ROOT / "coffee" / "coffee.log"

HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SilverPalace 局域网只读监控</title>
<style>
  body { margin: 0; background: #10171b; color: #f4f1e9; font-family: sans-serif; }
  .wrap { max-width: 980px; margin: 0 auto; padding: 10px; }
  video { width: 100%; background: #000; border-radius: 8px; display: block; }
  pre { background: #182328; padding: 10px; border-radius: 8px; font-size: 12px;
        overflow-x: auto; white-space: pre-wrap; max-height: 240px; }
  .bar { display: flex; justify-content: space-between; align-items: center;
         margin: 6px 0; font-size: 13px; color: #a1b1b4; gap: 8px; }
  .btn { background: #22323a; color: #f4f1e9; border: 1px solid #354c57; border-radius: 6px;
         padding: 3px 10px; font-size: 12px; cursor: pointer; }
</style>
</head>
<body>
<div class="wrap">
  <div class="bar">
    <span>NVENC H.264 + AAC (MSE)</span>
    <button id="muteBtn" class="btn" type="button">开启声音</button>
    <span id="st">连接中…</span>
  </div>
  <video id="v" autoplay muted playsinline controls></video>
  <pre id="log">等待日志…</pre>
</div>
<script>
const v = document.getElementById('v');
const muteBtn = document.getElementById('muteBtn');
function syncMuteBtn() {
  muteBtn.textContent = v.muted ? '开启声音' : '已开启声音';
}
muteBtn.addEventListener('click', () => {
  v.muted = !v.muted;
  if (!v.muted) v.play().catch(() => {});
  syncMuteBtn();
});
v.addEventListener('volumechange', syncMuteBtn);

const mime = 'video/mp4; codecs="avc1.64002A, mp4a.40.2"';
const ms = new MediaSource();
v.src = URL.createObjectURL(ms);
ms.addEventListener('sourceopen', async () => {
  const sb = ms.addSourceBuffer(mime);
  const q = [];
  let busy = false;
  function pump() {
    if (busy || !q.length || sb.updating) return;
    busy = true;
    try {
      sb.appendBuffer(q.shift());
    } catch (e) {
      busy = false;
    }
  }
  sb.addEventListener('updateend', () => {
    busy = false;
    if (v.buffered.length) {
      const end = v.buffered.end(v.buffered.length - 1);
      if (end - v.currentTime > 3.5) v.currentTime = end - 1.2;
      if (end - v.buffered.start(0) > 25 && !sb.updating) {
        try { sb.remove(0, end - 10); } catch (e) {}
      }
    }
    pump();
  });
  try {
    const res = await fetch('/stream.mp4');
    const reader = res.body.getReader();
    v.play().catch(() => {});
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      q.push(value);
      pump();
    }
  } catch (e) {}
});

async function poll() {
  try {
    const r = await fetch('/status');
    const j = await r.json();
    document.getElementById('st').textContent = `推流 ${j.fps.toFixed(1)} FPS · 观看 ${j.clients} 人`;
    document.getElementById('log').textContent = j.log || '(暂无日志)';
  } catch (e) {}
  setTimeout(poll, 2000);
}
poll();
</script>
</body>
</html>
"""


def _local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.168.1.1", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def _latest_log_text(n: int = 15) -> str:
    candidates = [p for p in (CARD_LOG, COFFEE_LOG) if p.is_file()]
    if not candidates:
        return ""
    latest = max(candidates, key=lambda p: p.stat().st_mtime)
    try:
        lines = latest.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
        return "\n".join(lines)
    except OSError:
        return ""


def grab_raw_rgb() -> bytes | None:
    try:
        with socket.create_connection(("127.0.0.1", 47321), timeout=2) as s:
            s.sendall(b'{"op":"raw_frame"}')
            chunks = []
            while True:
                buf = s.recv(262144)
                if not buf:
                    break
                chunks.append(buf)
        data = b"".join(chunks)
        if not data.startswith(b"RAW1") or len(data) < 12:
            return None
        w = int.from_bytes(data[4:8], "little")
        h = int.from_bytes(data[8:12], "little")
        if (w, h) != (1920, 1080):
            return None
        return data[12 : 12 + w * h * 3]
    except OSError:
        return None


class Broadcaster:
    AUDIO_RATE = 48000
    AUDIO_CH = 2
    AUDIO_BYTES_PER_SAMPLE = 4  # s16le * 2ch

    def __init__(
        self,
        fps: int = 30,
        bitrate: str = "6M",
        maxrate: str = "8M",
        audio_target: str = "SilverPalaceClient",
    ) -> None:
        self._fps = fps
        self._bitrate = bitrate
        self._maxrate = maxrate
        self._audio_target = audio_target
        self._lock = threading.Lock()
        self._audio_lock = threading.Lock()
        self._audio_buf = bytearray()
        self._clients: list[socket.socket] = []
        self._init_segment = b""
        self._latest_rgb = b"\x00" * (1920 * 1080 * 3)
        self.actual_fps = 0.0
        self._proc: subprocess.Popen | None = None
        self._audio_w_fd: int | None = None
        self._has_pw_cat = bool(shutil.which("pw-cat"))

    def start(self) -> None:
        gop = max(10, self._fps // 2)
        audio_r, audio_w = os.pipe()
        self._audio_w_fd = audio_w
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "1920x1080",
            "-r",
            str(self._fps),
            "-i",
            "pipe:0",
            "-f",
            "s16le",
            "-ar",
            str(self.AUDIO_RATE),
            "-ac",
            str(self.AUDIO_CH),
            "-i",
            f"pipe:{audio_r}",
            "-c:v",
            "h264_nvenc",
            "-profile:v",
            "high",
            "-preset",
            "p1",
            "-tune",
            "ull",
            "-zerolatency",
            "1",
            "-pix_fmt",
            "yuv420p",
            "-g",
            str(gop),
            "-b:v",
            self._bitrate,
            "-maxrate",
            self._maxrate,
            "-bufsize",
            self._maxrate,
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-f",
            "mp4",
            "-movflags",
            "frag_keyframe+empty_moov+default_base_moof",
            "pipe:1",
        ]
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            pass_fds=(audio_r,),
        )
        os.close(audio_r)
        threading.Thread(target=self._grab_loop, daemon=True).start()
        if self._has_pw_cat and self._audio_target:
            threading.Thread(target=self._audio_loop, daemon=True).start()
        threading.Thread(target=self._feed_loop, daemon=True).start()
        threading.Thread(target=self._read_loop, daemon=True).start()

    def _audio_loop(self) -> None:
        # 仅在有客户端观看时抓取指定进程的 PipeWire 音频，绕过系统全局静音
        max_buf = self.AUDIO_RATE * self.AUDIO_BYTES_PER_SAMPLE // 5  # 最多缓存 200ms，避免声音滞后
        pw_proc: subprocess.Popen | None = None
        while True:
            with self._lock:
                need = bool(self._clients) or not self._init_segment
            if not need:
                if pw_proc is not None:
                    pw_proc.terminate()
                    try:
                        pw_proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        pw_proc.kill()
                    pw_proc = None
                    with self._audio_lock:
                        self._audio_buf.clear()
                time.sleep(0.2)
                continue
            if pw_proc is None or pw_proc.poll() is not None:
                pw_proc = subprocess.Popen(
                    [
                        "pw-cat",
                        "--record",
                        "--raw",
                        "--target",
                        self._audio_target,
                        "--rate",
                        str(self.AUDIO_RATE),
                        "--channels",
                        str(self.AUDIO_CH),
                        "--format",
                        "s16",
                        "-",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
            assert pw_proc.stdout
            chunk = pw_proc.stdout.read(3200)
            if not chunk:
                pw_proc.wait()
                pw_proc = None
                time.sleep(0.5)
                continue
            with self._audio_lock:
                self._audio_buf.extend(chunk)
                if len(self._audio_buf) > max_buf:
                    drop = (len(self._audio_buf) - max_buf) & ~(self.AUDIO_BYTES_PER_SAMPLE - 1)
                    if drop:
                        del self._audio_buf[:drop]

    def _take_audio(self, nbytes: int) -> bytes:
        with self._audio_lock:
            avail = len(self._audio_buf) & ~(self.AUDIO_BYTES_PER_SAMPLE - 1)
            if avail >= nbytes:
                out = bytes(self._audio_buf[:nbytes])
                del self._audio_buf[:nbytes]
                return out
            if avail > 0:
                out = bytes(self._audio_buf[:avail]) + b"\x00" * (nbytes - avail)
                del self._audio_buf[:avail]
                return out
        return b"\x00" * nbytes

    def _grab_loop(self) -> None:
        while True:
            with self._lock:
                need = bool(self._clients) or not self._init_segment
            if not need:
                time.sleep(0.2)
                continue
            fr = grab_raw_rgb()
            if fr is not None:
                self._latest_rgb = fr
            time.sleep(0.02)

    def _feed_loop(self) -> None:
        assert self._proc and self._proc.stdin and self._audio_w_fd is not None
        interval = 1.0 / self._fps
        sample_acc = 0.0
        samples_per_frame = self.AUDIO_RATE / self._fps
        cnt = 0
        t_mark = time.monotonic()
        next_t = time.monotonic()
        while True:
            with self._lock:
                has_clients = bool(self._clients) or not self._init_segment
            if has_clients:
                now = time.monotonic()
                if next_t < now - 0.2:
                    next_t = now
                sample_acc += samples_per_frame
                n_samples = int(sample_acc)
                sample_acc -= n_samples
                pcm = self._take_audio(n_samples * self.AUDIO_BYTES_PER_SAMPLE)
                try:
                    # 每次同步喂入等时长视频帧与 PCM 音频，锁定音画时钟
                    self._proc.stdin.write(self._latest_rgb)
                    self._proc.stdin.flush()
                    os.write(self._audio_w_fd, pcm)
                except OSError:
                    break
                cnt += 1
                now = time.monotonic()
                if now - t_mark >= 1.0:
                    self.actual_fps = cnt / (now - t_mark)
                    cnt = 0
                    t_mark = now
                next_t += interval
                sleep_s = next_t - time.monotonic()
                if sleep_s > 0:
                    time.sleep(sleep_s)
            else:
                self.actual_fps = 0.0
                next_t = time.monotonic()
                time.sleep(0.2)

    def _read_loop(self) -> None:
        assert self._proc and self._proc.stdout
        buf = bytearray()
        init_parts = bytearray()
        pending_moof = bytearray()
        while True:
            chunk = self._proc.stdout.read(65536)
            if not chunk:
                break
            buf.extend(chunk)
            # 按标准 MP4 box 长度头精确拆包，避免破坏分片边界
            while len(buf) >= 8:
                size = int.from_bytes(buf[0:4], "big")
                btype = bytes(buf[4:8])
                if size < 8 or len(buf) < size:
                    break
                box = bytes(buf[:size])
                del buf[:size]
                if not self._init_segment:
                    if btype in (b"ftyp", b"moov"):
                        init_parts.extend(box)
                        if btype == b"moov":
                            self._init_segment = bytes(init_parts)
                    continue
                if btype == b"moof":
                    pending_moof = bytearray(box)
                elif btype == b"mdat" and pending_moof:
                    frag = bytes(pending_moof) + box
                    pending_moof.clear()
                    with self._lock:
                        dead = []
                        for c in self._clients:
                            try:
                                c.sendall(frag)
                            except OSError:
                                dead.append(c)
                        for c in dead:
                            self._clients.remove(c)

    def add_client(self, sock: socket.socket) -> bytes:
        with self._lock:
            self._clients.append(sock)
            return self._init_segment

    def remove_client(self, sock: socket.socket) -> None:
        with self._lock:
            if sock in self._clients:
                self._clients.remove(sock)

    def client_count(self) -> int:
        with self._lock:
            return len(self._clients)


class ThreadedHTTP(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main() -> None:
    ap = argparse.ArgumentParser(description="SilverPalace 局域网只读监控（NVENC MSE）")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--bitrate", default="6M")
    ap.add_argument("--maxrate", default="8M")
    ap.add_argument("--audio-target", default="SilverPalaceClient")
    args = ap.parse_args()

    bc = Broadcaster(
        fps=args.fps,
        bitrate=args.bitrate,
        maxrate=args.maxrate,
        audio_target=args.audio_target,
    )
    bc.start()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/":
                body = HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/status":
                body = json.dumps(
                    {"fps": bc.actual_fps, "clients": bc.client_count(), "log": _latest_log_text()},
                    ensure_ascii=False,
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/stream.mp4":
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                init = bc.add_client(self.connection)
                try:
                    if init:
                        self.connection.sendall(init)
                    while True:
                        time.sleep(1.0)
                except OSError:
                    pass
                finally:
                    bc.remove_client(self.connection)
            else:
                self.send_error(404)

    ip = _local_ip()
    print(f"只读监控已启动：http://{ip}:{args.port}", flush=True)
    ThreadedHTTP((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
