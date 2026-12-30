# OpenCode 鲸鱼娘 · USB 直连插件

适用于 LILYGO T-Display-S3 和已刷好的板载播放固件（协议 3）。插件在 OpenCode 内运行。电脑只通过 USB 发送状态，无需后台服务、Python 环境或视频素材。

## 安装

安装前先彻底退出 OpenCode。若有旧版 Python 桥接窗口，请关闭它。使用 Linux 自启服务的旧版用户需执行一次 `systemctl --user disable --now lilygo-whale.service`。

将 `host/lilygo-whale.js` 复制到下方插件目录。已有同名文件时请先备份。自定义配置目录的用户请使用自己的 OpenCode 配置目录下的 `plugins` 文件夹。

| 平台 | 默认目录 |
| --- | --- |
| Linux | `~/.config/opencode/plugins/` |
| Windows | `%USERPROFILE%\.config\opencode\plugins\` |

重启 OpenCode 并打开本地项目。看到 LINUX 或 WINDOWS 说明已连接。所有权限请求都在 OpenCode 内操作。关闭所有本地实例约 5.5 秒后，板子显示「Waiting for USB」并继续播放离线动画。此时仍可按 GPIO14 翻转显示或短按 BOOT 触发闲置互动。

## 连接排查

- Linux 默认识别唯一的 ESP32-S3 USB 串口。当前用户需要对目标 `/dev/ttyACM*` 有读写权限，并能运行 `/usr/bin/stty`。多块板子可在启动 OpenCode 前设置 `LILYGO_PORT=/dev/ttyACM0` 或 `LILYGO_SERIAL`。
- Windows x64 使用系统串口。Bun 运行时使用内置 FFI，Node 运行时需要在 OpenCode 配置目录执行一次 `npm install koffi`。自动检测失败或有多个端口时，设置用户环境变量 `LILYGO_PORT` 为实际端口，例如 `COM5`，然后重启 OpenCode。Windows 尚未实机验证。
- 只在运行 OpenCode 后端的电脑上安装。串口监视器、旧版桥接和刷机工具都会影响连接。设置 `LILYGO_DEBUG=1` 可在终端查看握手和状态回执。
- 卸载时将 `lilygo-whale.js` 移出插件目录并重启 OpenCode。
