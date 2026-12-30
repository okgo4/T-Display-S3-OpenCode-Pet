# OpenCode 鲸鱼娘 · LILYGO T-Display-S3

让 [dsh-pet](https://github.com/PC2005-cloud/dsh-pet) 的鲸鱼娘在 USB 小屏上显示 OpenCode 的工作进度。左边播放动作，右边用 JetBrains Mono Bold 显示英文状态。看到「Approve?」时，回到 OpenCode 处理权限请求或回答问题。

| Idle | Working | Approve? | Done |
| :---: | :---: | :---: | :---: |
| ![待机呼吸](assets/preview/daiji-huxi-xiuxian.gif) | ![忙碌点按](assets/preview/gongzuozhuangtai-manglu-dianan.gif) | ![踱步张望](assets/preview/gongzuozhuangtai-yuandi-duobu-zhangwang.gif) | ![雀跃庆祝](assets/preview/gongzuozhuangtai-queyue-qingzhu.gif) |

上图是上游 GIF 动作预览。**110 个动作全部保存在板子的 16 MB Flash 中**。ESP32-S3 负责选片、解码和绘制，文字区自动匹配画面边缘的底色。仅接电源也能播放闲置动画和响应按键。

- **硬件**　LILYGO T-Display-S3 标准版，ESP32-S3，ST7789 横屏 320 × 170，16 MB Flash，8 MB PSRAM。其他型号请先核对屏幕和引脚。
- **电脑**　Linux 或 Windows x64、本地 OpenCode V1、支持数据传输的 USB-C 线。Linux 已用 OpenCode 1.19.3 和实板联调，Windows 尚未实机验证。
- **连接**　OpenCode 插件只通过 USB 发送状态和心跳，不传输屏幕画面。日常使用无需单独运行脚本、配置开机服务或给板子设置 Wi-Fi。Python 和 FFmpeg 仅用于构建动画包。

## 快速开始

从 GitHub 下载并完整解压项目，保留目录结构。以下命令都在项目根目录运行。**已刷入本版 H.264 固件和动画包的板子可以直接从第 2 步开始。旧版 MPEG-1 动画包与新版固件不兼容，升级时需要同时更新两者。**

### 1. 首次刷入固件

需要完整源码和 [PlatformIO Core](https://docs.platformio.org/en/latest/core/installation/index.html)。旧版推流固件需要更新分区表和动画分区。先关闭 OpenCode、旧版桥接程序和串口监视器。用 Python 3.9+ 在项目根目录构建动画分区，Windows 上可将下方的 `python` 换成 `py -3`。FFmpeg 仅在这个构建步骤使用。

```sh
python -m pip install -r tools/requirements.txt
python tools/pack_media.py
pio device list
pio run
```

> [!WARNING]
> 上传会重写引导程序、分区表、应用及动画数据，原来的双应用分区和文件系统将被替换。请先核对板型，备份并校验整片 Flash。发布包里的 `firmware/whale-app.bin` 仅包含应用，不能写到地址 0。动画分区和固件必须成对更新，请使用下方的完整上传命令。

确认备份可用后，执行与你的系统对应的一条命令。把示例端口替换为上一步查到的端口。

```sh
# Linux
pio run -t upload --upload-port /dev/ttyACM0

# Windows
pio run -t upload --upload-port COM5
```

上传包含约 15 MB 动画数据，请等待上传和校验完成再拔线。出现「Waiting for USB」和待机动作，说明固件已启动。

### 2. 安装直连插件

完全退出 OpenCode，复制 [lilygo-whale.js](host/lilygo-whale.js) 到 OpenCode 配置目录的 `plugins` 文件夹。**从旧版升级时先关掉桥接窗口**，如果之前配置了 Linux 自启，再执行一次 `systemctl --user disable --now lilygo-whale.service`。已有同名插件时请先备份。

**Linux**

```sh
config="${OPENCODE_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/opencode}"
mkdir -p "$config/plugins"
cp host/lilygo-whale.js "$config/plugins/"
```

**Windows PowerShell**（默认配置路径）

```powershell
$dir = "$HOME\.config\opencode\plugins"
New-Item -ItemType Directory -Force -Path $dir | Out-Null
Copy-Item .\host\lilygo-whale.js $dir
```

Windows 的 Bun 运行时使用内置 FFI。使用 Node 运行时需在 OpenCode 配置目录执行一次 `npm install koffi`。更多说明见[插件安装指南](host/README.md)。

### 3. 确认连接

用数据线连接开发板，重新打开 OpenCode 并进入本地项目。屏幕显示 LINUX 或 WINDOWS 后即可发起对话。关闭所有 OpenCode 实例约 5.5 秒后，屏幕显示「Waiting for USB」，继续播放离线动画。

如果打开项目后仍显示「Waiting for USB」，检查设备权限、数据线和插件路径，确认旧版服务及串口监视器已退出。多个 ESP32 设备同时连接时可设置 `LILYGO_PORT`。

## 状态与播放规则

| 屏幕状态 | 触发条件 | 动作 |
| --- | --- | --- |
| Idle | 没有活跃任务 | 呼吸、转向、移动和随机动作 |
| Thinking | 开始对话或重试 | 思考冒泡 |
| Working | 工具排队或执行中 | 忙碌点按 |
| Reviewing | 工具返回结果 | 清点归档 |
| Approve? | 存在未答复的权限请求或问题 | 踱步张望，直到收到答复 |
| Done | 本轮正常结束 | 雀跃庆祝一次 |
| Error | 会话报告错误 | 垂头叹气一次 |

多个会话同时运行时，优先显示 **等待批准 → 出错了 → 工作完成 → 正在工作 → 思考中 → 整理中 → 闲置**。从工作转到整理前至少显示 5 秒工作状态，审批请求可立即打断。完成和错误提示保留约 5 秒，没有新任务时让当前片段播完。拒绝或中止不会触发庆祝。「Done」只表示本轮会话结束。

- **短按 GPIO14** 可将屏幕旋转 180°。闲置时，**短按 BOOT（GPIO0）** 会随机播放一个互动动作。两个按键都不会批准 OpenCode 请求。
- **自动播放** 从 66 个闲置片段中选择。待机占 10%，转向和移动各占 5%，其余 80% 按上游分类权重抽取。为保持角色清晰，部分字幕和过宽片段已退出自动轮播。
- **手动点播** 支持全部 110 个片段。独立测试时可关闭 OpenCode，使用[可选调试工具](docs/GUIDE.md)查看编号、演示和点播。
- **板载播放** 在构建时将原始 WebM 等比适配为 160 × 170 的静音 H.264 片段，常用状态优先保留细节。固件按 12 帧/秒播放，通过色度插值和轻度帧间降噪减少杂色与闪烁，并在明暗边界适度增强轮廓。断开电脑后继续使用同一套片库。

## 隐私与维护

插件在本机临时目录中记录各实例的状态名和心跳时间，优先级最高的状态由一个实例发送到串口。无需监听 UDP 端口。插件不向板子发送对话、文件路径、会话 ID 或密钥，也不能进行审批。

[运行与维护指南](docs/GUIDE.md) 包含串口选择、插件卸载、动作筛选、源码结构、测试及打包命令。

## 致谢与许可

本项目的原创代码采用 [MIT 许可证](LICENSE)。第三方代码、字体和角色素材各自遵循下列许可。

角色形象源于 [上善无形](https://space.bilibili.com/4456176) 的「溟月」和 [ZipZipPipe](https://space.bilibili.com/4168597) 的女仆鲸鱼娘设计。动作、预览及播放配置来自 [PC2005-cloud/dsh-pet](https://github.com/PC2005-cloud/dsh-pet)。角色素材遵循 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.zh-hans)，请保留署名、限非商业使用，并以相同方式共享。

[素材来源和版本](assets/ATTRIBUTION.md) · [上游代码许可](assets/LICENSE-dsh-pet.txt) · [h264bsd 许可](docs/LICENSE-h264bsd.md) · [Apache 2.0](docs/Apache-2.0.txt) · [JetBrains Mono 字体许可](docs/OFL.txt) · [LILYGO 屏幕接线示例](https://github.com/Xinyuan-LilyGO/T-Display-S3/tree/main/examples/Arduino_GFXDemo)
