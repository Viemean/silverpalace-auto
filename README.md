<p align="center"><img src="icon_public.png" width="160" alt="SilverPalace 自动助手图标"></p>

<h1 align="center">SilverPalace 白银之城自动助手</h1>

一个窗口管两个活动脚本：

| 活动 | 脚本 | 做什么 |
|---|---|---|
| 竞秘 · 红藤秘弈 | `campaign.py` → `pilot.py` | 自动打完每个角色的三个难度，3/3 后切到下一个角色；输了直接重新挑战；从不点「红藤尽头」；界面默认勾选自动领奖，每次消耗 5 行程，遇到补充提示只取消 |
| 咖啡工坊 | `coffee/coffee.py` | 日常营业：自动打所有未通关关卡并领奖；日常·速刷：理论与实践做 5 杯就退出领奖，循环到体力不够；峰值营业：每局做满并领奖，循环到体力不够 |

竞秘默认使用旧策略。勾选「新策略（测试）」启用 E_s，14 回合关卡满槽时可能自动出售知情者以换卡，无法撤销。不希望自动卖卡请保持默认设置。其他回合数沿用原商店规则。

## 下载即用（不用装 Python）

到 [Releases](https://github.com/Gloaming02/silverpalace-auto/releases) 下载，二选一：

- `SilverPalace-*-win64.zip`：解压到一个固定文件夹，双击 `SilverPalace\SilverPalace.exe`。不要在压缩包里直接双击。进度和日志存在这个文件夹里。
- `SilverPalace-*.exe`：单文件，双击即用。第一次会解压到 `%LOCALAPPDATA%\SilverPalace`（几秒），以后直接打开。

再双击一次只会把已开的窗口调到前面，不会开第二个。界面窗口会按屏幕大小和游戏位置自动摆放，拖过的大小位置会记住。

## 使用前须知

1. **游戏画面分辨率（不含标题栏和边框）必须是 1920×1080**（窗口化或全屏都行）。竞秘的识别按这个分辨率做，其他分辨率会直接停下并提示「游戏最小化或尺寸变化」。
2. **游戏语言要选简体中文**：识别读的是简体按钮和文字，游戏设成繁体或其他语言时竞秘认不出画面。电脑系统是繁体 Windows 没关系（v1.0.8 起）。
3. **需要管理员权限**：游戏以管理员运行，点击助手也必须是管理员。打开程序时会弹出一次「是否允许此应用更改设备」，点「是」；点「否」程序不会打开。
4. **运行时会占用鼠标**：游戏不接受后台点击，每次点击会把游戏短暂切到前台，挂机时没法正常用电脑。游戏窗口不能最小化（被别的窗口挡住没关系）。
5. **首次打开可能弹出「Windows 已保护你的电脑」**：程序没有数字签名，点「更多信息 → 仍要运行」。
6. 游戏放在第二块屏幕上运行未经测试。

自己打包：`powershell -ExecutionPolicy Bypass -File build.ps1 -Public`（在 dist_public 生成 ZIP 和单文件 EXE）

## 从源码启动

双击桌面「SilverPalace 自动助手」，或：

```
pythonw -I -X utf8 app.pyw
```

- 程序打开时就要管理员权限（弹一次 UAC），之后竞秘的点击助手 `clicker.py` 和咖啡脚本都不再弹窗。
- 开始之后如果没有跑起来，运行记录里会写原因。第一次玩竞秘请先手动打完新手教学。
- 两个脚本不能同时跑。F8 随时停止。

## 依赖

Python 3.11，`pip install onnxocr-ppocrv6==0.0.1 onnxruntime opencv-python numpy pillow mss`

游戏窗口要求：简体中文界面、1920×1080 游戏画面。

## 主要文件

- `app.pyw` 界面
- `campaign.py` 菜单流程（开局、结算、领奖、换角色）
- `pilot.py` 局内循环（出牌、弃牌、商店）
- `strategy.py` / `advise.py` / `market.py` / `score.py` 决策和计分
- `look.py` 文字识别（PP-OCRv6 small，Windows OCR 兜底）、`capture.py` 后台截图、`recog.py` 手牌识别
- `clicker.py` 管理员点击助手（127.0.0.1:47321）
- `HANDOFF.md` 机制、攻略和交接说明

## 声明

非官方的个人自动化工具，与游戏开发商无关。使用前请确认符合游戏规则，风险自负。MIT 许可。


### 发布包检查

执行 `powershell -ExecutionPolicy Bypass -File build.ps1 -Public`。脚本移除可选的视频解码库，检测是否需要额外的 ONNX Runtime DLL，并运行打包后的 OCR 自检。检查失败会停止构建。发行包只包含 PP-OCRv6 small 的检测、识别权重和字典。封包时会检查开发模块和文件清单，校验 ZIP、EXE 中的压缩数据，并输出文件大小。
