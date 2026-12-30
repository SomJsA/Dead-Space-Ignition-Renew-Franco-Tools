# How to get `Franco.marker`

移植版和 Godot 版共用这份游戏数据包。<br>
The Port and Godot editions use the same game-data package.

## 1. 网盘下载 / Cloud download

[Google Drive 下载 Franco.marker](https://drive.google.com/file/d/1FHmAxZoDe9Q47nm7_S2Cqpt4KH057h9M/view) · 2,405,517,205 字节

[Download Franco.marker from Google Drive](https://drive.google.com/file/d/1FHmAxZoDe9Q47nm7_S2Cqpt4KH057h9M/view) · 2,405,517,205 bytes

SHA-256

```text
f651102473837c7e29a79bf6e96f0c4bbee4a72cf79013828e0870769d6661f4
```

下载完成后保留文件名 `Franco.marker`，在游戏启动器中选择「导入 Franco.marker」。

Keep the filename `Franco.marker` and select **Import Franco.marker** in the game launcher.

## 2. DIY / 自行制作

### 准备工具和原文件 / Prepare the tools and source files

从 [Franco Tools v0.2.0](https://github.com/SomJsA/Dead-Space-Ignition-Renew-Franco-Tools/releases/tag/v0.2.0) 下载工具，核对 SHA-256 后解压，在 `franco.py` 所在目录打开终端。安装 Python 3.10+。生成 OGV 需要可在终端运行的 FFmpeg（含 `libtheora`）和 FFprobe。运行 `python franco.py build --help` 可列出画质档。

Download [Franco Tools v0.2.0](https://github.com/SomJsA/Dead-Space-Ignition-Renew-Franco-Tools/releases/tag/v0.2.0), verify its SHA-256, and extract it. Open a terminal in the folder containing `franco.py`. Install Python 3.10 or later. To encode OGV videos, put FFmpeg with `libtheora` and FFprobe on your PATH. Run `python franco.py build --help` to list the presets.

`--xbox` 指向你已有的可读 Xbox 360 标题目录，也就是直接包含 `default.xex`、`Resource` 和 `scripts` 的那一层。已有解包后的 `Franco` 目录也可以作为输入。工具原样读取这些文件。

For `--xbox`, select your existing readable Xbox 360 title folder containing `default.xex`, `Resource`, and `scripts`. An already extracted `Franco` folder also works as input. The tool reads your source files as they are.

```text
58410A7B/
├── default.xex
├── Resource/
├── scripts/
└── …
```

### 检查、生成和校验 / Inspect, build, and verify

先用 `inspect` 检查文件的匹配情况。将下面的输入和输出路径换成你自己的路径。输出选择一个新目录。

Run `inspect` to check your source files. Replace the sample paths with your own and put the output in a new folder.

```powershell
python franco.py inspect --xbox "D:/MyGameData/Xbox/58410A7B"
python franco.py build --xbox "D:/MyGameData/Xbox/58410A7B" --output "D:/Franco-DIY/Franco.marker"
python franco.py verify "D:/Franco-DIY/Franco.marker" --decode-videos
```

默认使用 `720p`。可在 `build` 命令末尾加 `--preset compact`、`--preset 360p`、`--preset 540p` 或 `--preset original`。`compact` 把影片限制在 400×240 以内。`original` 以片源分辨率和最高预设质量生成有损 OGV。各档都生成同一种 `Franco.marker`，包内保留原始 BIK。最后一条命令会复算包内校验和并检查所有影片。

The default is `720p`. Add `--preset compact`, `--preset 360p`, `--preset 540p`, or `--preset original` to the build command. `compact` fits videos inside 400×240 pixels. `original` produces lossy OGV at source resolution using the highest preset quality. Every preset produces the same `Franco.marker` layout and retains the source BIK files. The final command checks the archive's file hashes and all videos.

### 可选的 PS3 影片 / Optional PS3 videos

如果也有可读的 PS3 游戏目录，可以给 `inspect` 和 `build` 加上 `--ps3 "D:/MyGameData/PS3/NPUB30269"`。工具会从 `USRDIR/resource/movies/` 筛出与 Xbox 文件逐字节相同的影片。当前数据包仍需 Xbox 的标题程序、关卡及脚本。

If you also have readable PS3 files, add `--ps3 "D:/MyGameData/PS3/NPUB30269"` to the inspect and build commands. The tool reuses matching videos from `USRDIR/resource/movies/`. The Xbox title files, levels, and scripts are still required.

### 在客户端使用 / Use the data in a client

**Windows B5** 打开 `HLEIG-Online.exe`，选「导入 Franco.marker」。已经解包的玩家可以选「选择已有游戏数据」，指向包含标记文件的 `Franco` 目录。两版可使用同一份游戏数据。

**Windows B5** Open `HLEIG-Online.exe` and choose **Import Franco.marker**. If you already extracted the archive, choose **Locate game data** and select the `Franco` directory containing the marker file. Both editions can use the same game data.

**Android B5** 在启动器点「导入 Franco.marker」，选中刚生成的文件。支持 DIY 包的早期启动器也可使用相同入口。

**Android B5** In the launcher, choose **Import Franco.marker** and select the package. Earlier launchers with DIY archive support use the same control.

若手机文件选择器隐藏 `.marker` 扩展名，可把同一文件命名为 `Franco.marker.zip` 后再选择。两个文件名对应相同的 ZIP 内容和校验值。

If the phone's file picker hides `.marker` files, rename the same file to `Franco.marker.zip` and select it. Both names refer to identical ZIP bytes and checksums.

**iOS B5（Godot）** 自签安装时保留文件共享。通过「文件」把完整的 `Franco.marker` 放进应用的 `Documents` 根目录，回到大厅点「导入 Franco.marker」。先为数据包和解包后的文件同时预留空间。后续启动会复用导入后的数据，存档位于独立的 `Documents/Saves`。

**iOS B5 (Godot)** Keep file sharing enabled when you self-sign and install the app. In Files, copy the complete `Franco.marker` into the app's `Documents` root. Return to the lobby and tap **Import Franco.marker**. Allow space for the archive and the extracted files at the same time. Later launches reuse the imported data. Saves live separately in `Documents/Saves`.

[更多参数 / More options](README.md) · [画质与空间比较 / Video quality and size](QUALITY.md)
