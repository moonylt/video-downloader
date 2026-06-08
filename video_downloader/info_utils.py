# video_downloader/info_utils.py
"""Video information extraction using ffprobe."""

import json
import subprocess
import os
import sys
from typing import Dict, Optional

# Windows-specific: hide console window for subprocesses
if sys.platform == 'win32':
    STARTUPINFO = subprocess.STARTUPINFO
    STARTF_USESHOWWINDOW = subprocess.STARTF_USESHOWWINDOW
    SW_HIDE = subprocess.SW_HIDE

    def get_startupinfo():
        info = STARTUPINFO()
        info.dwFlags |= STARTF_USESHOWWINDOW
        info.wShowWindow = SW_HIDE
        return info
else:
    def get_startupinfo():
        return None


class VideoInfo:
    """Holds extracted video metadata."""

    def __init__(self):
        self.filename: str = ""
        self.width: int = 0
        self.height: int = 0
        self.resolution_text: str = ""
        self.fps: float = 0.0
        self.video_codec: str = ""
        self.video_bitrate: int = 0
        self.audio_codec: str = ""
        self.audio_bitrate: int = 0
        self.audio_sample_rate: int = 0
        self.audio_channels: int = 0
        self.duration_seconds: float = 0.0
        self.duration_text: str = ""
        self.file_size_bytes: int = 0
        self.file_size_text: str = ""

    def __str__(self) -> str:
        """Return formatted video info string."""
        lines = [
            f"文件名: {self.filename}",
            "",
            "视频:",
            f"  分辨率: {self.resolution_text}",
            f"  帧率: {self.fps:.0f} FPS",
            f"  编码: {self.video_codec}",
            f"  码率: {self._format_bitrate(self.video_bitrate)}",
            "",
            "音频:",
            f"  编码: {self.audio_codec}",
            f"  码率: {self._format_bitrate(self.audio_bitrate)}",
            f"  采样率: {self.audio_sample_rate // 1000} kHz",
            f"  声道: {self._channels_text()}",
            "",
            f"时长: {self.duration_text}",
            f"文件大小: {self.file_size_text}",
        ]
        return "\n".join(lines)

    def _format_bitrate(self, bitrate: int) -> str:
        """Format bitrate to human readable string."""
        if bitrate >= 1_000_000:
            return f"{bitrate / 1_000_000:.2f} Mbps"
        elif bitrate >= 1_000:
            return f"{bitrate / 1_000:.0f} Kbps"
        return f"{bitrate} bps"

    def _channels_text(self) -> str:
        """Get channel count as text."""
        if self.audio_channels == 2:
            return "立体声"
        elif self.audio_channels == 1:
            return "单声道"
        return f"{self.audio_channels} 声道"


def extract_video_info(filepath: str) -> Optional[VideoInfo]:
    """
    Extract video information using ffprobe.

    Args:
        filepath: Path to the video file.

    Returns:
        VideoInfo object if successful, None if failed.
    """
    if not os.path.isfile(filepath):
        return None

    try:
        cmd = [
            "ffprobe",
            "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            filepath
        ]
        result = subprocess.run(cmd, capture_output=True, timeout=30, startupinfo=get_startupinfo())

        if result.returncode != 0 or not result.stdout:
            return None

        # Decode output (JSON is UTF-8)
        try:
            json_str = result.stdout.decode('utf-8')
        except UnicodeDecodeError:
            json_str = result.stdout.decode('gbk', errors='replace')
        data = json.loads(json_str)
        return _parse_probe_data(filepath, data)

    except (subprocess.TimeoutExpired, json.JSONDecodeError, FileNotFoundError):
        return None


def _parse_probe_data(filepath: str, data: Dict) -> VideoInfo:
    """Parse ffprobe JSON output into VideoInfo."""
    info = VideoInfo()
    info.filename = os.path.basename(filepath)

    # Parse format info
    format_data = data.get("format", {})
    info.duration_seconds = float(format_data.get("duration", 0))
    info.duration_text = _format_duration(info.duration_seconds)
    info.file_size_bytes = int(format_data.get("size", 0))
    info.file_size_text = _format_file_size(info.file_size_bytes)

    # Parse streams
    for stream in data.get("streams", []):
        codec_type = stream.get("codec_type", "")

        if codec_type == "video":
            info.width = int(stream.get("width", 0))
            info.height = int(stream.get("height", 0))
            info.resolution_text = _resolution_text(info.width, info.height)

            # Frame rate
            fps_str = stream.get("r_frame_rate", "0/1")
            if "/" in fps_str:
                num, den = fps_str.split("/")
                info.fps = float(num) / float(den) if float(den) != 0 else 0
            else:
                info.fps = float(fps_str)

            info.video_codec = _codec_name(stream.get("codec_name", "unknown"))
            info.video_bitrate = int(stream.get("bit_rate", 0))

        elif codec_type == "audio":
            info.audio_codec = stream.get("codec_long_name", stream.get("codec_name", "unknown"))
            if "AAC" in info.audio_codec:
                info.audio_codec = "AAC-LC"
            info.audio_bitrate = int(stream.get("bit_rate", 0))
            info.audio_sample_rate = int(stream.get("sample_rate", 0))
            info.audio_channels = int(stream.get("channels", 0))

    return info


def _format_duration(seconds: float) -> str:
    """Format duration in seconds to human readable."""
    if seconds <= 0:
        return "未知"
    minutes = int(seconds // 60)
    secs = int(seconds % 60)
    if minutes >= 60:
        hours = minutes // 60
        minutes = minutes % 60
        return f"{hours}时{minutes}分{secs}秒"
    return f"{minutes}分{secs}秒"


def _format_file_size(bytes_size: int) -> str:
    """Format file size in bytes to human readable."""
    if bytes_size >= 1_000_000_000:
        return f"{bytes_size / 1_000_000_000:.2f} GB"
    elif bytes_size >= 1_000_000:
        return f"{bytes_size / 1_000_000:.0f} MB"
    elif bytes_size >= 1_000:
        return f"{bytes_size / 1_000:.0f} KB"
    return f"{bytes_size} B"


def _resolution_text(width: int, height: int) -> str:
    """Get resolution with quality label."""
    text = f"{width} × {height}"
    if height >= 2160:
        return f"{text} (4K UHD)"
    elif height >= 1440:
        return f"{text} (2K QHD)"
    elif height >= 1080:
        return f"{text} (1080p FHD)"
    elif height >= 720:
        return f"{text} (720p HD)"
    elif height >= 480:
        return f"{text} (480p SD)"
    return text


def _codec_name(codec: str) -> str:
    """Convert codec code to friendly name."""
    codec_names = {
        "hevc": "HEVC (H.265)",
        "h265": "HEVC (H.265)",
        "h264": "H.264 (AVC)",
        "avc": "H.264 (AVC)",
        "av1": "AV1",
        "vp9": "VP9",
        "mpeg4": "MPEG-4",
    }
    return codec_names.get(codec.lower(), codec.upper())


def check_ffprobe_available() -> bool:
    """Check if ffprobe is available on the system."""
    try:
        subprocess.run(["ffprobe", "-version"], capture_output=True, timeout=5, startupinfo=get_startupinfo())
        return True
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
