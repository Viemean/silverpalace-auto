<p align="center"><img src="icon_public.png" width="160" alt="SilverPalace 自动助手图标"></p>

<h1 align="center">SilverPalace 白银之城自动助手（Linux）</h1>

基于 [Gloaming02/silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto) 修改的 Linux 版，移除了 Windows 相关依赖，支持在 `gamescope` 下不抢鼠标后台挂机，并合并了一些自用的打牌策略调整。

## 功能

- **竞秘 · 红藤秘弈**：自动打完角色当前未通难度，全通后切下一个角色，输了自动重开，不会点「红藤尽头」。默认启用融合 `E_s` 策略（命令行加 `--classic` 可切回经典策略）。
- **咖啡工坊**：支持日常营业、三杯速刷（第 5 关轻点加热，3 杯退出领奖）、五杯速刷（理论与实践 5 杯退出领奖）和峰值营业，自动循环到体力不足。

## 准备环境

游戏需设为 **简体中文**、**1920×1080**，推荐用 `gamescope` 启动：

1. 安装 `obs-vkcapture`（用于默认抓帧），以及 `libei`（用于 `gamescope` 虚拟鼠标输入）。
2. 在 Steam / Lutris 启动参数里加上 `OBS_VKCAPTURE=1`。
   - 实测使用 [dwproton-11.0-19](https://dawn.wine/dawn-winery/dwproton/releases/tag/dwproton-11.0-19) 跑 `gamescope` 时，还需要加上 `VKD3D_CONFIG=no_descriptor_heap` 和 `WINE_DISABLE_VULKAN_OPWR=1` 才能正常进游戏。
   - Steam 启动项参考：
     ```bash
     gamescope -w 1920 -h 1080 -W 1920 -H 1080 -- env OBS_VKCAPTURE=1 VKD3D_CONFIG=no_descriptor_heap WINE_DISABLE_VULKAN_OPWR=1 %command%
     ```

## 运行

建议用系统 Python 建虚拟环境，避免 `uv` 自带 Python 在 Linux 下出现 Tkinter 字体回退卡顿：

```bash
uv venv --clear -p /usr/bin/python3
uv sync
uv run python app.pyw
```

打开界面后按 **F7** 开始，**F8** 随时停止（全局热键读取 `/dev/input`，需要把当前用户加入 `input` 组或具备对应权限）。

## 抓帧与输入后端

主界面可以直接切换，也支持用环境变量 `SP_CAPTURE` / `SP_INPUT` 指定：

- **`gamescope`（推荐）**：`vkcapture` + `libei`（需 `obs-vkcapture` 和 `OBS_VKCAPTURE=1`，不抢宿主机鼠标）
- **`gamescope`（不装 `obs-vkcapture`）**：`pipewire` + `libei`（需 `pw-dump`、`gst-launch-1.0`）
- **不用 `gamescope`（裸跑 XWayland）**：`vkcapture` + `uinput`（需 `OBS_VKCAPTURE=1`、`/dev/uinput` 权限、`xwininfo`）

## 其他

- 如需在局域网看画面，可另开终端运行 `uv run python linux_monitor.py`（只读监控，NVENC）。
- 原项目地址：[Gloaming02/silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto)
