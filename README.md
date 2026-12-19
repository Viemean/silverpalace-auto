<p align="center"><img src="icon_public.png" width="160" alt="SilverPalace 自动助手图标"></p>

<h1 align="center">SilverPalace 白银之城自动助手（Linux 独立分支）</h1>

一个窗口管两个活动脚本，当前分支仅保留 Linux 支持，后续与上游同步采用按需 cherry-pick。

| 活动 | 脚本 | 做什么 |
|---|---|---|
| 竞秘 · 红藤秘弈 | `campaign.py` → `pilot.py` | 自动打完每个角色的三个难度，3/3 后切到下一个角色；输了直接重新挑战；从不点「红藤尽头」；默认启用融合 `E_s` 策略（CLI 加 `--classic` 可切回旧策略） |
| 咖啡工坊 | `coffee/coffee.py` | 日常营业：自动打所有未通关关卡并领奖；日常·速刷：理论与实践做 5 杯就退出领奖，循环到体力不够；峰值营业：每局做满并领奖，循环到体力不够 |

## 抓帧与输入后端（解耦设计）

`clicker.py`（监听 `127.0.0.1:47321`）将抓帧与输入拆开，可在 GUI 界面直接切换，也可通过环境变量或 `backend.json` 配置：

| 维度 | 可选值 | 说明 |
|---|---|---|
| 抓取（`SP_CAPTURE`） | `vkcapture` / `pipewire` | 默认 `vkcapture`（监听 `obs-vkcapture` DMA-BUF，含 `libvkcapture_unpack.so` 10-bit `AB30`/`AR30` C 解包，无覆盖层、空闲 0% CPU）；`pipewire` 直读 gamescope `Video/Source`（`1920×1080 BGRx`，依赖 `pw-dump` + `gst-launch-1.0`，默认 `SP_PW_FPS=10`） |
| 输入（`SP_INPUT`） | `libei` / `uinput` | 默认 `libei`（直连 `$XDG_RUNTIME_DIR/gamescope-*-ei`，依赖 `libei.so.1`，不占宿主机鼠标）；`uinput` 使用 `/dev/uinput` + `xwininfo` 定位 XWayland 窗口 |

切换结果保存在本地 `backend.json`（已被 `.gitignore` 忽略）。

## 使用前须知

1. **游戏画面分辨率必须是 1920×1080**：推荐通过 `gamescope` 启动游戏，并在安装 `obs-vkcapture` 后添加 `OBS_VKCAPTURE=1`。
   - 实测 [dwproton-11.0-19](https://dawn.wine/dawn-winery/dwproton/releases/tag/dwproton-11.0-19) 在 `gamescope` 下还需配置以下环境变量才能正常启动：
     - `VKD3D_CONFIG=no_descriptor_heap`
     - `WINE_DISABLE_VULKAN_OPWR=1`
   - Steam 启动项参考：
     ```fish
     gamescope -w 1920 -h 1080 -W 1920 -H 1080 -- env OBS_VKCAPTURE=1 VKD3D_CONFIG=no_descriptor_heap WINE_DISABLE_VULKAN_OPWR=1 %command%
     ```
2. **游戏语言需为简体中文**：文字识别仅使用本地 `PP-OCRv6`。
3. **局域网只读监控（可选）**：`uv run python linux_monitor.py`（NVENC H.264 + PipeWire AAC）。
4. **快捷键**：F7 开始，F8 随时停止（基于 `/dev/input` 键盘事件，需对应读取权限）。

## 启动方式

```fish
uv venv --clear -p /usr/bin/python3
uv sync
uv run python app.pyw
```

> 说明：建议基于系统 Python（如 `/usr/bin/python3`）创建 `.venv`，避免 standalone Python 的 Tkinter 字体回退卡顿。

## 主要文件

- `app.pyw` Tkinter GUI 与后端切换入口
- `clicker.py` 解耦抓帧/输入服务（`127.0.0.1:47321`）
- `linux_pipewire.py` gamescope PipeWire 视频源抓取后端
- `linux_vkcapture.py` `obs-vkcapture` DMA-BUF 抓取后端
- `linux_libei.py` gamescope `libei` 输入注入后端
- `linux_uinput.py` `/dev/uinput` 虚拟鼠标与全局快捷键监听
- `linux_monitor.py` 局域网只读 NVENC 监控服务
- `campaign.py` / `pilot.py` 竞秘菜单流程与局内循环
- `es_play.py` / `es_shop.py` / `es_value.py` 融合 `E_s` 策略
- `look.py` / `capture.py` / `recog.py` 抓帧、OCR（PP-OCRv6）与手牌识别
- `coffee/coffee.py` 咖啡工坊脚本
