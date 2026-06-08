# video_downloader/downloader.py
"""yt-dlp download core logic with progress tracking."""

import subprocess
import re
import os
import json
import threading
import sys
from typing import Callable, Optional, Dict, List
from dataclasses import dataclass
from enum import Enum

# Windows-specific: hide console window for subprocesses
if sys.platform == 'win32':
    import ctypes
    STARTUPINFO = subprocess.STARTUPINFO
    STARTF_USESHOWWINDOW = subprocess.STARTF_USESHOWWINDOW
    SW_HIDE = subprocess.SW_HIDE

    def get_startupinfo():
        """Get startupinfo to hide console window."""
        info = STARTUPINFO()
        info.dwFlags |= STARTF_USESHOWWINDOW
        info.wShowWindow = SW_HIDE
        return info
else:
    def get_startupinfo():
        return None


@dataclass
class VideoFormat:
    """Represents a single video/audio format option."""
    format_id: str
    ext: str
    height: int
    fps: Optional[float]
    vcodec: str
    acodec: str
    bitrate: Optional[int]
    filesize: Optional[int]  # File size in bytes
    note: str


@dataclass
class AvailableFormats:
    """Container for all available formats for a video."""
    video_formats: List[VideoFormat]
    audio_formats: List[VideoFormat]
    title: str


class QualityLevel(Enum):
    """Quality level presets."""
    BEST = "best"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


QUALITY_FORMATS = {
    QualityLevel.BEST: "bestvideo+bestaudio/best",
    QualityLevel.HIGH: "bv*[height<=1080]+ba/b[height<=1080]",
    QualityLevel.MEDIUM: "bv*[height<=720]+ba/b[height<=720]",
    QualityLevel.LOW: "bv*[height<=480]+ba/b[height<=480]",
}


class DownloadResult(Enum):
    """Download result status."""
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


class DownloadTask:
    """Represents a single download task."""

    def __init__(self, url: str, title: str = "未知"):
        self.url = url
        self.title = title
        self.status: DownloadResult | None = None
        self.output_path: str | None = None
        self.error_message: str | None = None
        self.video_info: Dict | None = None
        self.selected_format: str | None = None  # Selected format string for download

    def __repr__(self):
        return f"DownloadTask({self.title}, {self.status})"


class Downloader:
    """Manages yt-dlp downloads with progress tracking."""

    def __init__(self):
        self._process: subprocess.Popen | None = None
        self._cancelled: bool = False
        self._running: bool = False

    def is_running(self) -> bool:
        """Check if download is currently running."""
        return self._running

    def cancel(self) -> None:
        """Cancel current download."""
        self._cancelled = True
        if self._process:
            self._process.terminate()

    def download(
        self,
        task: DownloadTask,
        output_dir: str,
        cookies_path: Optional[str] = None,
        quality: QualityLevel = QualityLevel.BEST,
        progress_callback: Optional[Callable[[int, str], None]] = None,
        title_callback: Optional[Callable[[str], None]] = None,
    ) -> DownloadResult:
        """
        Download a single video.

        Args:
            task: DownloadTask object with URL.
            output_dir: Directory to save the file.
            cookies_path: Path to cookies file (optional).
            quality: Quality level preset (fallback if no selected_format).
            progress_callback: Function called with (percent, status_text).
            title_callback: Function called when title is extracted.

        Returns:
            DownloadResult indicating success/failure/cancellation.
        """
        self._cancelled = False
        self._running = True

        try:
            # Build yt-dlp command - use task's selected format if available
            if task.selected_format:
                format_str = task.selected_format
            else:
                format_str = QUALITY_FORMATS.get(quality, QUALITY_FORMATS[QualityLevel.BEST])
            cmd = [
                "yt-dlp",
                "-f", format_str,
                "--merge-output-format", "mp4",
                "-o", os.path.join(output_dir, "%(title)s [%(id)s].%(ext)s"),
                "--no-playlist",
                "--newline",  # Force progress output on new lines
                "--progress",
                task.url
            ]

            if cookies_path:
                cmd.extend(["--cookies", cookies_path])

            # Start process with hidden console window
            self._process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=1,
                cwd=output_dir,
                startupinfo=get_startupinfo()
            )

            # Parse output (decode bytes with UTF-8, fallback to GBK)
            for raw_line in self._process.stdout:
                if self._cancelled:
                    task.status = DownloadResult.CANCELLED
                    break

                # Decode line
                try:
                    line = raw_line.decode('utf-8')
                except UnicodeDecodeError:
                    line = raw_line.decode('gbk', errors='replace')

                # Extract title from Destination line
                if "[download] Destination:" in line:
                    match = re.search(r"Destination: (.+)$", line)
                    if match:
                        filename = match.group(1)
                        title_match = re.search(r"^(.+?) \[", filename)
                        if title_match:
                            extracted_title = title_match.group(1)
                            task.title = extracted_title
                            if title_callback:
                                title_callback(extracted_title)

                # Extract progress percentage
                progress_match = re.search(r"\[download]\s+(\d+\.\d+)%", line)
                if progress_match:
                    percent = int(float(progress_match.group(1)))
                    status = f"下载中: {percent}%"
                    if progress_callback:
                        progress_callback(percent, status)

                # Check for merging
                if "[Merger]" in line:
                    if progress_callback:
                        progress_callback(100, "合并音视频...")
                    match = re.search(r"Merging formats into \"(.+)\"", line)
                    if match:
                        task.output_path = match.group(1)

                # Check for errors
                if "ERROR:" in line:
                    task.error_message = line.strip()

            # Wait for process to complete
            self._process.wait()

            if self._cancelled:
                return DownloadResult.CANCELLED

            if self._process.returncode == 0:
                task.status = DownloadResult.SUCCESS
                return DownloadResult.SUCCESS
            else:
                task.status = DownloadResult.FAILED
                return DownloadResult.FAILED

        except FileNotFoundError:
            task.error_message = "yt-dlp 未安装"
            task.status = DownloadResult.FAILED
            return DownloadResult.FAILED
        except Exception as e:
            task.error_message = str(e)
            task.status = DownloadResult.FAILED
            return DownloadResult.FAILED
        finally:
            self._running = False
            self._process = None

    def download_threaded(
        self,
        task: DownloadTask,
        output_dir: str,
        cookies_path: Optional[str] = None,
        quality: QualityLevel = QualityLevel.BEST,
        progress_callback: Optional[Callable[[int, str], None]] = None,
        title_callback: Optional[Callable[[str], None]] = None,
        complete_callback: Optional[Callable[[DownloadResult], None]] = None,
    ) -> threading.Thread:
        """
        Start download in a separate thread.

        Returns:
            The thread object running the download.
        """
        def run():
            result = self.download(
                task, output_dir, cookies_path, quality,
                progress_callback, title_callback
            )
            if complete_callback:
                complete_callback(result)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread


def check_ytdlp_available() -> bool:
    """Check if yt-dlp is available on the system."""
    try:
        subprocess.run(["yt-dlp", "--version"], capture_output=True, timeout=5, startupinfo=get_startupinfo())
        return True
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def fetch_video_title(url: str, cookies_path: Optional[str] = None, timeout: int = 10) -> Optional[str]:
    """
    Fetch video title using yt-dlp simulate mode without downloading.

    Args:
        url: Video URL to fetch title from.
        cookies_path: Path to cookies file (optional).
        timeout: Timeout in seconds.

    Returns:
        Video title string if successful, None if failed.
    """
    cmd = [
        "yt-dlp",
        "--print", "title",
        "--simulate",
        "--no-playlist",
        url
    ]

    if cookies_path:
        cmd.extend(["--cookies", cookies_path])

    try:
        # Capture as bytes first, then decode with multiple encodings
        result = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            startupinfo=get_startupinfo()
        )

        if result.returncode == 0:
            # Try UTF-8 first, then fall back to GBK for Windows
            raw_output = result.stdout.strip()
            try:
                title = raw_output.decode('utf-8')
            except UnicodeDecodeError:
                title = raw_output.decode('gbk', errors='replace')
            title = " ".join(title.split())  # Clean whitespace
            return title if title else None
        return None

    except subprocess.TimeoutExpired:
        return None
    except FileNotFoundError:
        return None
    except Exception:
        return None


def fetch_available_formats(url: str, cookies_path: Optional[str] = None, timeout: int = 15) -> Optional[AvailableFormats]:
    """
    Fetch available formats for a video using yt-dlp JSON output.

    Args:
        url: Video URL.
        cookies_path: Path to cookies file (optional).
        timeout: Timeout in seconds.

    Returns:
        AvailableFormats object with parsed format options.
    """
    cmd = [
        "yt-dlp",
        "-j",
        "--no-download",
        "--no-playlist",
        url
    ]

    if cookies_path:
        cmd.extend(["--cookies", cookies_path])

    try:
        # Capture as bytes, decode with UTF-8 (JSON is always UTF-8)
        result = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout
        )

        if result.returncode == 0:
            raw_output = result.stdout
            try:
                json_str = raw_output.decode('utf-8')
            except UnicodeDecodeError:
                json_str = raw_output.decode('gbk', errors='replace')
            data = json.loads(json_str)
            return _parse_formats_json(data)
        return None

    except (subprocess.TimeoutExpired, json.JSONDecodeError, FileNotFoundError):
        return None
    except Exception:
        return None


def _parse_formats_json(data: Dict) -> AvailableFormats:
    """Parse yt-dlp JSON format list."""
    video_formats = []
    audio_formats = []
    title = data.get("title", "未知")

    for fmt in data.get("formats", []):
        height = fmt.get("height") or 0
        vcodec = fmt.get("vcodec", "none")
        acodec = fmt.get("acodec", "none")

        is_video = vcodec != "none" and height > 0
        is_audio = acodec != "none" and vcodec == "none"

        format_obj = VideoFormat(
            format_id=fmt.get("format_id", ""),
            ext=fmt.get("ext", ""),
            height=height,
            fps=fmt.get("fps"),
            vcodec=vcodec,
            acodec=acodec,
            bitrate=fmt.get("tbr") or fmt.get("bitrate"),
            filesize=fmt.get("filesize") or fmt.get("filesize_approx"),
            note=fmt.get("format_note", "") or fmt.get("resolution", "")
        )

        if is_video:
            video_formats.append(format_obj)
        elif is_audio:
            audio_formats.append(format_obj)

    # Sort video by height descending, audio by bitrate descending
    video_formats.sort(key=lambda f: f.height, reverse=True)
    audio_formats.sort(key=lambda f: f.bitrate or 0, reverse=True)

    return AvailableFormats(
        video_formats=video_formats,
        audio_formats=audio_formats,
        title=title
    )
