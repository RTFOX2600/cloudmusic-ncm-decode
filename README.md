# 声匣 · 网易云 NCM 音乐解码

把本地网易云音乐 NCM 文件批量导出为 MP3、FLAC 或 M4A，保留原始音频、专辑封面和歌曲信息。可按歌曲 ID 联网获取歌词，并将可用的中文翻译一起写入音频文件。

![声匣在 Windows 上完成五首歌曲的批量导出](docs/images/queue.png)

## 下载与运行

打开 [GitHub Releases](https://github.com/RTFOX2600/cloudmusic-ncm-decode/releases)，在对应版本的 **Assets** 中按设备选择。发行包已包含 Python 运行环境。

| 设备 | 下载文件 | 使用方法 |
| --- | --- | --- |
| Windows，Intel 或 AMD 64 位 | `Soundbox-Windows-x64.exe` | 双击运行 |
| Mac，Apple 芯片 | `Soundbox-macOS-arm64.zip` | 解压后打开「声匣」 |
| Mac，Intel 处理器 | `Soundbox-macOS-x64.zip` | 解压后打开「声匣」 |

Mac 可在苹果菜单的「关于本机」中查看芯片或处理器。当前 macOS 发行包未经 Apple 公证。

## 使用

1. 点击「添加文件」，选择一首或多首 `.ncm` 歌曲。队列自动过滤重复选择的文件。
2. 默认保存到每首歌旁的 `decrypted` 文件夹。需要集中导出时，点击「更改目录」。
3. 「联网写入歌词和翻译」默认开启。取消勾选即可完全离线解码。
4. 点击「开始解码」。完成后点选队列中的歌曲，查看输出路径、歌词获取结果或失败原因。同名输出会自动编号。

输出格式取决于源文件中的音频。歌词按网易云歌曲 ID 匹配，有翻译时同时写入原词和译词；查不到歌词或网络超时时仍会保存音频。内嵌歌词的显示取决于播放器，可用 AIMP 查看。

## 从源码运行

使用带 Tkinter 的 Python 3.12。克隆仓库后，在项目根目录创建虚拟环境。

```sh
python -m venv .venv
```

Windows PowerShell 使用 `.\.venv\Scripts\Activate.ps1` 激活环境，macOS 使用 `source .venv/bin/activate`。随后运行：

```sh
python -m pip install -r requirements.txt
python main.py
```

## 测试与发布

运行 `python -m unittest -v` 执行离线回归测试。测试自行生成输入文件。

在 GitHub Actions 手动运行 **Build and release** 可构建三个平台包。推送新的 `v*` 版本标签后，工作流会在各自平台运行测试、打包，并将三个程序包和 `SHA256SUMS.txt` 发布到该标签的 GitHub Release。[查看工作流](.github/workflows/release.yml)

此项目仅供交流学习使用。
