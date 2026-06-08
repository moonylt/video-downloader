# 视频下载器

基于 yt-dlp 的视频下载工具，支持 YouTube 和 Bilibili。

## 功能

- 自动检测 Cookies 文件（B站高清下载）
- 动态获取可用画质/音质选项
- 默认选择最高质量下载
- VIP 状态检测（1080p+提示）
- 批量下载支持
- 实时进度显示
- 下载完成后显示视频信息

## 使用

### 方式一：直接运行 exe

双击 `dist/视频下载器.exe`

### 方式二：Python 运行

```bash
pip install yt-dlp ffmpeg
python src/run_downloader.py
```

## 依赖

- Python 3.11+
- yt-dlp
- ffmpeg (含 ffprobe)

## Cookies 使用

将 `cookies.txt` 放在程序同目录下，或点击"更换文件"手动选择。

## 打包

```bash
pyinstaller --onefile --noconsole --name "视频下载器" src/run_downloader.py
```