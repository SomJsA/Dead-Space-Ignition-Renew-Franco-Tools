# How to get `Franco.marker`

移植版和 Godot 版共用这份游戏数据包。<br>
The Port and Godot editions use the same game-data package.

## 1. 网盘下载 / Cloud download

网盘链接和对应的 SHA-256 待添加。<br>
The download link and its SHA-256 checksum are pending.

## 2. DIY / 自行制作

### 准备工具和原文件 / Prepare the tools and source files

下载 [Franco Tools v0.1.0](https://github.com/SomJsA/HLEIG-Franco-Tools/releases/tag/v0.1.0)，解压并在 `franco.py` 所在目录打开终端。安装 Python 3.10+。如需生成 OGV，请准备支持 `libtheora` 的 FFmpeg 和 FFprobe，并确保两条命令都可用。

Download and extract [Franco Tools v0.1.0](https://github.com/SomJsA/HLEIG-Franco-Tools/releases/tag/v0.1.0). Open a terminal in the folder containing `franco.py`. Install Python 3.10 or later. To encode OGV videos, put FFmpeg with `libtheora` and FFprobe on your PATH.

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

默认使用 720p Theora、质量 7。更看重空间时，在 `build` 命令末尾加 `--preset 540p`。最后一条命令会复算包内校验和并检查所有影片。

The default is 720p Theora at quality 7. Add `--preset 540p` to the build command for a smaller result. The final command checks the archive's file hashes and all videos.

### 可选的 PS3 影片 / Optional PS3 videos

如果也有可读的 PS3 游戏目录，可以给 `inspect` 和 `build` 加上 `--ps3 "D:/MyGameData/PS3/NPUB30269"`。工具会从 `USRDIR/resource/movies/` 筛出与 Xbox 文件逐字节相同的影片。当前数据包仍需 Xbox 的标题程序、关卡及脚本。

If you also have readable PS3 files, add `--ps3 "D:/MyGameData/PS3/NPUB30269"` to the inspect and build commands. The tool reuses matching videos from `USRDIR/resource/movies/`. The Xbox title files, levels, and scripts are still required.

### 在客户端使用 / Use the data in a client

**Windows B3** 先把刚生成并校验通过的包解到一个新目录。打开启动器，选「选择已有游戏数据」，指向刚解出的 `Franco`。两个前端都可选同一个目录。

**Windows B3** Extract the package you just built and verified into a new folder. In the launcher, choose **Locate game data** and select the extracted `Franco` directory. Both editions can use that directory.

```powershell
python -m zipfile -e "D:/Franco-DIY/Franco.marker" "D:/Franco-DIY/Franco"
```

**Android** 在带导入功能的启动器里选「导入 Franco.marker」，然后选择刚生成的 `Franco.marker` 文件。

**Android** Open the launcher's **Import Franco.marker** option and select the package file.

[更多参数 / More options](README.md) · [画质与空间比较 / Video quality and size](QUALITY.md)
