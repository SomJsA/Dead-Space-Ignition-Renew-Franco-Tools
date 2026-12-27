# Franco Tools

[How to get `Franco.marker` · 网盘下载与 DIY 指南](HOW_TO_GET_FRANCO.md)

给 [Dead Space Ignition Port](https://github.com/SomJsA/HLEIG) 制作和核验本地 `Franco.marker` 的命令行工具。工作在 Windows、Linux 和 macOS 的本地文件目录。运行 `inspect` 与普通 `verify` 需要 Python 3.10 或更新版本。转码及逐帧检查还需要提供带 `libtheora` 的 FFmpeg 和 FFprobe。

This offline tool builds the Xbox-based data package shared by both Dead Space Ignition Port clients. Start with your own readable game directories. PS3 supplies optional media that matches the Xbox catalog byte for byte. The repository contains the builder, file names and checksum catalog.

[FFmpeg 的 Theora 说明](https://ffmpeg.org/ffmpeg-codecs.html#libtheora) · [Godot 的视频播放说明](https://docs.godotengine.org/en/stable/tutorials/animation/playing_videos.html)

## Xbox 360 原文件

准备有权读取的 Xbox 360 `58410A7B` 本地游戏目录。选中直接包含 `default.xex`、`Resource`、`scripts` 及关卡子目录的那一层，也可以传已导入的 `Franco` 目录。工具从文件系统中的可读目录开始。受保护的容器、平台密钥和许可证由各平台官方安装或备份流程处理。

```powershell
python franco.py inspect --xbox "D:/MyGameData/Xbox/58410A7B"
python franco.py build --xbox "D:/MyGameData/Xbox/58410A7B" --output "D:/Franco-720p/Franco.marker"
python franco.py verify "D:/Franco-720p/Franco.marker" --decode-videos
```

`inspect` 报告当前客户端所用 Xbox 修订中匹配、缺失或不同的文件。支持的 Xbox 目录清单包含 333 个文件。工具核对每个文件的尺寸和 SHA-256，然后构建统一的数据包。Windows 启动器、Android 导入和既有客户端继续认 `Franco.marker` 和包内的标准目录。完成后将新包放到单独位置，用客户端的导入入口测试。保留已发布的固定文件和已有存档。

## 用 PS3 原文件补影片

对自己已安装且可读的 PS3 `NPUB30269`，选择游戏目录、`USRDIR` 或 `resource/movies`。先独立核对 PS3，再把它和 Xbox 目录同时交给工具。

```powershell
python franco.py inspect --ps3 "D:/MyGameData/PS3/NPUB30269"
python franco.py inspect --xbox "D:/MyGameData/Xbox/58410A7B" --ps3 "D:/MyGameData/PS3/NPUB30269"
python franco.py build --xbox "D:/MyGameData/Xbox/58410A7B" --ps3 "D:/MyGameData/PS3/NPUB30269" --output "D:/Franco-mixed/Franco.marker"
```

候选影片与 Xbox 清单逐项对比，SHA-256 一致的 PS3 文件可以替代缺失的同一份 Xbox BIK。已实测的 PS3 样本中，有 37 段影片逐字节相同，另 8 段需使用 Xbox 文件。每份包都还需要 Xbox 的 `default.xex`、脚本和关卡。仅有 PS3 输入时可以查看素材匹配结果，当前 Xbox 和 Godot 客户端的完整数据包仍需要 Xbox 标题目录。使用 PS3 原生逻辑的发布需要另行定义其数据格式。

## 清晰度、体积和可选输入

可以先转一段影片比较画面和大小。

```powershell
python franco.py transcode --input "D:/MyGameData/Xbox/58410A7B/Resource/Movies/Comic1_5.bik" --output "D:/VideoCheck/comic1_5.ogv" --preset 720p
```

| `--preset` | Theora 输出上限 | 默认质量 |
| --- | --- | --- |
| `compact` | 400×240 范围，宽屏 1280×720 片源输出 400×224 | 4 |
| `360p` | 360p | 5 |
| `540p` | 540p | 7 |
| `720p` | 720p，默认档 | 7 |
| `original` | 原始分辨率 | 10 |

各档保持原构图、帧率及影片时间线，低于目标尺寸的来源保持原尺寸。`original` 使用原画分辨率和最高预设质量生成 Godot 使用的 Theora，编码仍为有损。每个档位都将原始 BIK 逐字节保留在 `Franco.marker` 中。两端使用相同的文件名和目录结构，各档的 OGV 和整包散列会随输出改变。用 `--quality 1` 至 `--quality 10` 可覆盖档位的默认质量。

The presets control the resolution and Theora compression quality of the Godot cutscenes. Lower-resolution sources keep their dimensions. `original` encodes at source resolution with the highest preset quality and uses lossy compression. Every preset keeps the source BIKs, including their audio, and uses the same archive layout for both clients. Add `--quality 1` through `10` to override the default.

- `--existing-ogv` 可复用自己已经生成的完整 OGV 目录。工具核对编码、画面比例、帧数、标称帧率和解码告警。默认的既有包完整性验证只检查布局、ZIP 和 SHA-256，`--decode-videos` 再检查视频。
- `--extras` 可选，目录内可以带客户端认识的两份字体及本地化 TSV。文件名见 `catalog/xbox-58410A7B.json`。这些文件由使用者另行准备。
- 每次构建在输出目录所在磁盘生成临时文件。既有包约 2.24 GiB。新包和暂存 OGV 会同时占用空间，请按实际编码结果留磁盘余量。已存在的输出文件保留。

如需基于早期固定包做验收，可用 `verify` 复算现有包摘要。重建工具保留 Xbox 数据字节和兼容目录，生成的新 ZIP 及 OGV 有各自的 SHA-256。

[抽样比较与限制](QUALITY.md)

## 自测

```shell
python -m unittest discover -s tests -v
```

测试使用合成文件和 FFmpeg 的合成画面。仓库只包含代码、文件清单、校验信息、说明及测试。
