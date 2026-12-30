# 运行与维护指南

首次安装请先看 [README](../README.md)。本页的命令默认在项目根目录运行。电脑端压缩包可直接连接已刷好固件的板子，编译、测试和重新打包需要完整源码。

## 串口和播放选项

桥接程序默认查找唯一的 USB 设备 `303A:1001`，等待 `WHALE/1 READY` 后才发送状态。串口参数为 115200，连接中断后约每 2 秒重试。一次只启动一个桥接程序，关闭占用串口的监视器。

| 参数 | 用途 |
| --- | --- |
| `--port COM5` 或 `--port /dev/ttyACM0` | 直接指定串口，优先于自动选择 |
| `--serial SERIAL_NUMBER` | 按 USB 序列号选择，可应对端口号变化 |
| `--list` | 打印片段编号和名称后退出 |
| `--play 26` | 闲置时循环播放指定片段 |
| `--demo` | 循环展示七种状态 |
| `--verbose` | 查看视频名称、帧号、错误数和按键计数 |
| `--install` | 将插件复制到 OpenCode 配置目录后退出，Windows 启动脚本会自动执行 |

例如，在 Linux 上查看设备信息并指定端口运行，或在 Windows 上测试 COM5 端口。

```sh
.venv/bin/python -m serial.tools.list_ports -v
.venv/bin/python host/bridge.py --port /dev/ttyACM0 --verbose
```

```powershell
.\host\start-windows.cmd --port COM5 --demo
```

若 Linux 报串口权限不足，先用 `ls -l /dev/ttyACM0` 核对设备。系统装有 ACL 工具时，可以临时授权当前用户。重新插拔会重新创建设备节点。

```sh
sudo setfacl -m "u:$USER:rw" /dev/ttyACM0
```

## Linux 登录自启

适用于使用 systemd 用户服务的桌面环境。先确认手动启动正常，按 Ctrl+C 停止桥接程序，将项目放在固定位置。为保证开机后也能访问串口，请先为自己的设备配置持久权限。

新建 `~/.config/systemd/user/lilygo-whale.service`，示例假设项目在 `~/lilygo`。如果已有同名服务，使用 `systemctl --user cat lilygo-whale.service` 查看原配置，保留设备选择参数。

```ini
[Unit]
Description=OpenCode whale on LILYGO T-Display-S3

[Service]
ExecStart=%h/lilygo/.venv/bin/python %h/lilygo/host/bridge.py
Restart=on-failure
RestartSec=4

[Install]
WantedBy=default.target
```

```sh
systemctl --user daemon-reload
systemctl --user enable --now lilygo-whale.service
journalctl --user -u lilygo-whale.service -n 20
```

演示或刷机前运行 `systemctl --user stop lilygo-whale.service`，结束后运行 `systemctl --user start lilygo-whale.service`。更新电脑端代码后可运行 `systemctl --user restart lilygo-whale.service`。要取消自启并停止运行，使用 `systemctl --user disable --now lilygo-whale.service`。

## 插件管理

安装器优先使用 `OPENCODE_CONFIG_DIR`，其次为 `$XDG_CONFIG_HOME/opencode`。默认安装位置如下。

- Linux 为 `~/.config/opencode/plugins/lilygo-whale.js`
- Windows 为 `%USERPROFILE%\.config\opencode\plugins\lilygo-whale.js`

重复安装相同文件会直接跳过。若检测到内容不同的同名文件，安装器会停止。请先比较并备份原文件，再决定是否替换。卸载时停止电脑端，将该文件移出插件目录，然后重启 OpenCode。再次运行 Windows 启动脚本会重新安装插件。

插件每 1.5 秒发送心跳，约 5 秒没有心跳时显示「等待 OpenCode」。如果 OpenCode 运行在远程主机或独立容器中，本机桥接程序可能收不到其回环地址上的数据。

## 源码结构

| 路径 | 职责 |
| --- | --- |
| `host/lilygo-whale.js` | 接收 OpenCode 事件，管理会话、审批及状态切换 |
| `host/bridge.py` | 安装插件，汇总各实例心跳，控制连接和重试 |
| `host/transport.py` | 识别串口、握手、发送状态和 JPEG 帧、检查回执 |
| `host/library.py` | 选择动作，计算裁剪范围，调用 FFmpeg 解码 |
| `src/main.cpp` | 初始化屏幕、按键和 USB，校验并解码 JPEG，同步背景色 |
| `src/scene.cpp`、`src/player.cpp` | 绘制状态栏和播放离线 GIF，两者复用 160 × 170 像素缓冲区 |
| `assets/catalog.json` | 片段编号、范围、权重和动作分组 |

要调整自动播放范围，编辑 `assets/catalog.json` 中对应片段的 `automatic`，保存后重启桥接程序。该开关影响随机动作和点击回应。保留文件顺序，前七项与固件状态编号一一对应。镜像状态下会跳过标有 `noMirror` 的动作分类。

## 构建和测试

常规编译无需重新生成素材或字形。先按 README 安装电脑端依赖。在 Linux 上准备 PlatformIO Core、Node.js 22 和 g++ 后运行以下命令。

```sh
pio run
node --test tests/plugin.test.mjs
.venv/bin/python -m unittest discover -s tests
sh tests/playback.sh
.venv/bin/python tests/check_video.py
```

`tests/playback.sh` 使用 PlatformIO 已下载的 AnimatedGIF 库，检查状态栏缓冲区边界和离线帧时长。`tests/check_video.py` 解码所有 WebM 并校验传输帧大小。这些测试不需要连接实板。Python 格式与静态检查使用 `ruff.toml`，C++ 格式使用 `.clang-format`。

- 修改状态文字时，安装 Pillow，准备 Noto Sans CJK Bold 字体集合，运行 `.venv/bin/python tools/glyphs.py /path/to/NotoSansCJK-Bold.ttc` 重新生成 `src/labels.h`。
- 重新导入素材时，先备份自己的配置，再对照[上游版本](../assets/ATTRIBUTION.md)运行 `.venv/bin/python tools/catalog.py /path/to/dsh-pet`。该命令会重写索引、素材和固件引用。修改固件引用或字形后需要重新构建。
- 编译成功后运行 `.venv/bin/python tools/package.py` 生成 `whale-pc.zip` 和 `whale-source.zip`。前者包含电脑端和素材，后者另含固件源码、测试、工具以及应用镜像和 SHA-256 校验文件。脚本会替换同名本地发布包。请勿将整片 Flash 备份、用户服务或设备序列号加入发布包。
