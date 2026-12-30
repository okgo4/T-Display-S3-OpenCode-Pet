# 运行与维护指南

日常只需 [USB 直连插件](../host/README.md)。首次刷机请看 [README](../README.md)。以下命令都在项目根目录运行。

## 直连和故障排查

- 插件在 OpenCode 后端加载时启动。打开本地项目即可连接，关闭后不留常驻桥接进程。旧版 systemd 服务请用 `systemctl --user disable --now lilygo-whale.service` 停止并取消自启。
- 设备需在运行 OpenCode 后端的电脑上。远程服务器、容器或 WSL 需要能访问对应的 USB 设备。自动匹配唯一的 `303A:1001` 设备，插件等待板子发送 `WHALE/1 READY` 后才发送状态，并检查回执。超时或掉线时自动重试。
- Linux 通过系统提供的 `stty` 设置波特率和原始模式。Windows 自动选端口时短暂调用 PowerShell，指定 `LILYGO_PORT` 可跳过此步骤。两者均无需保持命令行窗口打开。
- 每个插件实例使用一份临时状态文件，文件名为时间戳和随机标识，内容为状态名。优先使用 `XDG_RUNTIME_DIR`，其次是 `LOCALAPPDATA` 或 `~/.cache` 下的 `lilygo-opencode` 子目录。最早启动的活跃实例汇总状态，其他实例不打开串口。进程异常退出后约 5 秒不再参与汇总。
- 设置 `LILYGO_DEBUG=1` 启动 OpenCode 可查看串口回执。Linux 如遇权限不足，先用 `ls -l /dev/ttyACM0` 核对设备，安装了 ACL 工具的系统可执行 `sudo setfacl -m "u:$USER:rw" /dev/ttyACM0` 临时授权。重新插拔后需重新授权或配置设备规则。
- 卸载时将 `lilygo-whale.js` 移出 OpenCode 的插件目录并重启。多块设备的选择方式见[插件说明](../host/README.md)。

## 可选调试工具

仅供独立演示和点播。为避免抢占串口，请先关闭 OpenCode 和串口监视器。以下命令任选一条，按 Ctrl+C 结束播放。可在播放命令后追加 `--port /dev/ttyACM0` 或 `--port COM5`。

```sh
python -m pip install pyserial==3.5
python tools/board.py --list
python tools/board.py --demo
python tools/board.py --play 26
```

## 源码结构

| 路径 | 职责 |
| --- | --- |
| `host/lilygo-whale.js` | 监听 OpenCode 事件、处理多实例状态、检测设备和收发串口消息 |
| `tools/board.py` | 独立演示、验证和手动点播 |
| `tools/pack_media.py` | 构建阶段计算裁剪范围，生成动画分区、帧索引和播放列表 |
| `src/main.cpp` | 初始化屏幕、按键和 USB，按需映射动画分区并校验片段 CRC32，同步背景色 |
| `src/scene.cpp`、`src/player.cpp` | 绘制状态栏、调度动作和解码 H.264，两者复用 160 × 170 像素缓冲区，播放器另用 40,800 字节保存降噪所需的亮度和色度 |
| `assets/catalog.json` | 片段编号、范围、权重和动作分组 |

要调整自动播放范围，编辑 `assets/catalog.json` 中对应片段的 `automatic`，保存后重新打包、编译并上传固件和动画分区。该开关影响随机动作和点击回应。保留文件顺序，前七项与固件状态编号一一对应。镜像状态下会跳过标有 `noMirror` 的动作分类。

## 构建和测试

首次构建需从现有 WebM 生成分区，后续仅修改固件逻辑时可复用。在 Linux 上准备 PlatformIO Core、Node.js 22、C 和 C++ 编译器后运行以下命令。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r tools/requirements.txt
.venv/bin/python tools/pack_media.py
pio run
node --test tests/plugin.test.mjs
.venv/bin/python -m unittest discover -s tests
sh tests/playback.sh
```

`tests/playback.sh` 使用与固件相同的解码器遍历所有片段，检查状态栏缓冲区边界、镜像、闲置池、互动和审批抢占，并验证切换片段时会清空降噪历史。Python 测试检查分区大小、片段位置、CRC32 和调试工具。Node 测试覆盖状态优先级、串口握手、多实例切换和断线重连，并检查插件只发送状态行和心跳。这些测试无需实板。

### 分区与协议

16 MB 板型使用 [partitions.csv](../partitions.csv)。应用分区从 `0x10000` 开始，占 768 KiB。独立动画分区从 `0xD0000` 开始，占 15.125 MiB。保留 NVS、OTA 元数据和崩溃日志，取消第二应用分区和 SPIFFS。请勿直接套用到其他 Flash 容量。固件中的片段偏移与 CRC 和动画包一一对应。重新生成媒体时，需要用 `pio run -t upload` 同时更新应用及分区。

构建时只取画面，移除声音。先等比缩放，再用 FFmpeg 的 `hqdn3d` 减少细碎颗粒，最后编码为 12 帧/秒的 H.264 Constrained Baseline。编码器关闭心理视觉纹理增强，按常用状态、其他自动动作和手动片段分配画质。每帧带有访问单元分隔符（AUD），用于构建时统计帧数。

板端采用 [h264bsd](https://github.com/oneam/h264bsd/tree/42bcb5d753ad86d84903354bf3c68423c28adb7b/src) 解码。解码器会改写输入，播放器在校验 CRC 后将当前片段复制到可写内存，随即释放 Flash 映射。解码输出按 160 × 176 对齐，绘制前跳过末尾 6 行填充。亮度与四邻域均值相差超过 12 级时增强局部对比，增量上限为 11 级，平坦区域保留降噪。应用和片库必须成对更新，旧版 MPEG-1 片库不能混用。解码器的授权见[许可说明](LICENSE-h264bsd.md)和 [Apache 2.0](Apache-2.0.txt)。

常规模式只发送 `WHALE/1 working LINUX` 等状态行，状态变化时立即发送，状态不变时每 1.5 秒保活。板端在 5.5 秒未收到消息后恢复离线闲置。回执格式为 `PLAY 片段编号 帧号 总显示帧数 错误数 3 0 按键计数`，其中 3 表示板载协议版本，0 表示未推流。点播模式额外发送一次 `SELECT 编号`，正常退出时发送 `SELECT -1` 恢复随机播放。

### 修改和打包

- 修改状态文字时，安装 Pillow，准备 [JetBrains Mono Bold](https://github.com/JetBrains/JetBrainsMono) 静态字体（当前字形使用 2.304 版），运行 `.venv/bin/python tools/glyphs.py /path/to/JetBrainsMono-Bold.ttf` 重新生成 `src/labels.h`。
- 重新导入素材时，先备份自己的配置，再对照[上游版本](../assets/ATTRIBUTION.md)运行 `.venv/bin/python tools/catalog.py /path/to/dsh-pet`。该命令会重写索引、素材和固件引用。修改固件引用或字形后需要重新构建。
- 编译成功后运行 `.venv/bin/python tools/package.py` 生成 `whale-pc.zip` 和 `whale-source.zip`。前者仅含直连插件、文档和许可，后者另含素材、固件源码、测试、工具、应用镜像、动画分区和 SHA-256 校验文件。打包前会核对固件中的片段索引和动画分区的 CRC32，检查通过后会替换同名本地发布包。请勿将整片 Flash 备份、用户服务或设备序列号加入发布包。
