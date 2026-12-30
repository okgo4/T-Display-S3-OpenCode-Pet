# OpenCode 鲸鱼娘 · LILYGO T-Display-S3

让 [dsh-pet](https://github.com/PC2005-cloud/dsh-pet) 的鲸鱼娘在 USB 小屏上显示 OpenCode 的工作进度。左边播放动作，右边显示中文状态。看到「等待批准」时，回到 OpenCode 处理权限请求或回答问题。

| 闲置 | 正在工作 | 等待批准 | 工作完成 |
| :---: | :---: | :---: | :---: |
| ![待机呼吸](assets/preview/daiji-huxi-xiuxian.gif) | ![忙碌点按](assets/preview/gongzuozhuangtai-manglu-dianan.gif) | ![踱步张望](assets/preview/gongzuozhuangtai-yuandi-duobu-zhangwang.gif) | ![雀跃庆祝](assets/preview/gongzuozhuangtai-queyue-qingzhu.gif) |

上图是上游 GIF 动作预览。连接电脑时使用原始 WebM 播放，屏幕右侧的文字区会跟随画面边缘的底色。

- **硬件**　LILYGO T-Display-S3 标准版，ESP32-S3，ST7789 横屏 320 × 170，16 MB Flash。其他型号请先核对屏幕和引脚。
- **电脑**　Linux 或 Windows，Python 3.9+、本地 OpenCode、支持数据传输的 USB-C 线。Linux 已用 OpenCode 1.19.3 和实板联调，Windows 已模拟验证串口选择与状态发送，尚未实机验证。
- **连接**　插件只在本机发送状态，电脑通过 USB 推送画面。无需给板子配置 Wi-Fi 或 API 密钥。

## 快速开始

从 GitHub 下载并完整解压项目，保留目录结构。以下命令都在项目根目录运行。**板子已经刷过本项目的高清播放固件，可以直接从第 2 步开始。**

### 1. 首次刷入固件

需要完整源码和 [PlatformIO Core](https://docs.platformio.org/en/latest/core/installation/index.html)。先用数据线连接板子，关闭占用串口的桥接程序和串口监视器。

```sh
pio device list
pio run
```

> [!WARNING]
> 上传会覆盖引导程序、分区表和应用。请先核对板型，备份并校验整片 Flash。发布包里的 `firmware/whale-app.bin` 仅包含应用，不能写到地址 0。

确认备份可用后，执行与你的系统对应的一条命令。把示例端口替换为上一步查到的端口。

```sh
# Linux
pio run -t upload --upload-port /dev/ttyACM0

# Windows
pio run -t upload --upload-port COM5
```

出现「等待 USB」和待机动作，说明固件已启动。

### 2. 启动电脑端

**Windows**　双击 `host/start-windows.cmd`，或在 PowerShell 中运行以下命令。首次启动会在 `host/.venv` 创建环境，联网安装依赖并复制 OpenCode 插件。保留窗口运行。

```powershell
.\host\start-windows.cmd
```

**Linux**　确保当前用户有串口读写权限。首次安装执行以下命令，以后只需运行最后一行。需要登录自启时参见[运行与维护指南](docs/GUIDE.md)。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r host/requirements.txt
.venv/bin/python host/bridge.py --install
.venv/bin/python host/bridge.py
```

### 3. 确认连接

完全退出并重新启动 OpenCode，打开本地项目，发起一次对话。屏幕下方的提示可以帮助定位连接问题。

| 屏幕提示 | 含义 | 下一步 |
| --- | --- | --- |
| 等待 USB | 板子还没收到电脑端状态 | 检查数据线、串口权限和桥接程序。多块板子时用 `--port` 指定端口 |
| 等待 OpenCode | USB 已连通，尚未收到插件心跳 | 确认插件装在运行 OpenCode 的电脑上，重启 OpenCode 并打开项目 |
| LINUX / WINDOWS | 正常模式下已收到插件心跳 | 开始对话，观察屏幕状态变化 |

想单独测试显示效果时，先关闭正在运行的桥接程序，再运行 `.venv/bin/python host/bridge.py --demo` 或 `.\host\start-windows.cmd --demo`。演示每 11 秒切换一次状态，不需要启动 OpenCode。按 Ctrl+C 退出后重新启动正常模式。

## 状态与播放规则

| 屏幕状态 | 触发条件 | 动作 |
| --- | --- | --- |
| 闲置 | 没有活跃任务 | 呼吸、转向、移动和随机动作 |
| 思考中 | 开始对话或重试 | 思考冒泡 |
| 正在工作 | 工具排队或执行中 | 忙碌点按 |
| 整理中 | 工具返回结果 | 清点归档 |
| 等待批准 | 存在未答复的权限请求或问题 | 踱步张望，直到收到答复 |
| 工作完成 | 本轮正常结束 | 雀跃庆祝一次 |
| 出错了 | 会话报告错误 | 垂头叹气一次 |

多个会话同时运行时，优先显示 **等待批准 → 出错了 → 工作完成 → 正在工作 → 思考中 → 整理中 → 闲置**。从工作转到整理前至少显示 5 秒工作状态，审批请求可立即打断。完成和错误提示保留约 5 秒，没有新任务时让当前片段播完。拒绝或中止不会触发庆祝。「工作完成」只表示本轮会话结束。

- **短按 GPIO14** 可将屏幕旋转 180°。电脑端在线且闲置时，**短按 BOOT（GPIO0）** 会随机播放一个互动动作。两个按键都不会批准 OpenCode 请求。
- **自动播放** 从 66 个闲置片段中选择。待机占 10%，转向和移动各占 5%，其余 80% 按上游分类权重抽取。为保持角色清晰，部分字幕和过宽片段已退出自动轮播。
- **手动点播** 支持全部 110 个片段。给启动命令加 `--list` 查看编号，加 `--play 26` 可在闲置时循环播放「写代码」。工作事件仍会优先显示。
- **画面传输** 由电脑端 FFmpeg 解码透明 WebM，按动作范围等比缩放成 160 × 170 的 JPEG 帧，目标 12 帧/秒。视频流中断时，固件切换到内置的 7 个 GIF。

## 隐私与维护

OpenCode 插件通过本机 UDP `127.0.0.1:43713` 发送协议版本、随机实例编号和状态，不发送对话、文件路径、会话 ID 或密钥。其他本机程序也能向该端口发送模拟状态。桥接程序没有审批能力。

[运行与维护指南](docs/GUIDE.md) 包含串口选择、Linux 登录自启、插件卸载、动作筛选、源码结构、测试及打包命令。

## 致谢与许可

本项目的原创代码采用 [MIT 许可证](LICENSE)。第三方代码、字体和角色素材各自遵循下列许可。

角色形象源于 [上善无形](https://space.bilibili.com/4456176) 的「溟月」和 [ZipZipPipe](https://space.bilibili.com/4168597) 的女仆鲸鱼娘设计。动作、预览及播放配置来自 [PC2005-cloud/dsh-pet](https://github.com/PC2005-cloud/dsh-pet)。角色素材遵循 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.zh-hans)，请保留署名、限非商业使用，并以相同方式共享。

[素材来源和版本](assets/ATTRIBUTION.md) · [上游代码许可](assets/LICENSE-dsh-pet.txt) · [AnimatedGIF 许可](docs/LICENSE-AnimatedGIF.txt) · [字体许可](docs/OFL.txt) · [LILYGO 屏幕接线示例](https://github.com/Xinyuan-LilyGO/T-Display-S3/tree/main/examples/Arduino_GFXDemo)
