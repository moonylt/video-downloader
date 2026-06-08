# video_downloader/cookies_utils.py
"""Cookies file detection and management utilities."""

import os
import re
import time
import urllib.parse
from pathlib import Path
from tkinter import filedialog


class CookiesManager:
    """Manages cookies file detection and selection."""

    DEFAULT_COOKIES_NAME = "cookies.txt"

    def __init__(self, base_dir: str = None):
        """
        Initialize cookies manager.

        Args:
            base_dir: Directory to check for default cookies file.
                      Defaults to current working directory.
        """
        self.base_dir = base_dir or os.getcwd()
        self.cookies_path: str | None = None
        self._auto_detect()

    def _auto_detect(self) -> bool:
        """
        Auto-detect cookies.txt in base directory.

        Returns:
            True if cookies file found and set, False otherwise.
        """
        default_path = os.path.join(self.base_dir, self.DEFAULT_COOKIES_NAME)
        if os.path.isfile(default_path):
            self.cookies_path = default_path
            return True
        return False

    def get_status_text(self) -> str:
        """
        Get status text for UI display.

        Returns:
            Status string describing current cookies state.
        """
        if self.cookies_path:
            filename = os.path.basename(self.cookies_path)
            return f"自动检测到 {filename} ✓"
        return "未检测到 cookies 文件"

    def has_cookies(self) -> bool:
        """Check if cookies file is available."""
        return self.cookies_path is not None and os.path.isfile(self.cookies_path)

    def select_cookies_file(self) -> bool:
        """
        Open file dialog to select cookies file.

        Returns:
            True if file selected and valid, False otherwise.
        """
        selected = filedialog.askopenfilename(
            title="选择 Cookies 文件",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
            initialdir=self.base_dir
        )
        if selected and os.path.isfile(selected):
            self.cookies_path = selected
            return True
        return False

    def reset(self) -> None:
        """Reset cookies path and re-run auto-detect."""
        self.cookies_path = None
        self._auto_detect()


def check_cookies_expiry(cookies_path: str) -> tuple[bool, str | None]:
    """
    Check if cookies file contains expired session data.

    Parses B站 SESSDATA format: hash%2Cexpiry%2Csignature (URL encoded)

    Args:
        cookies_path: Path to cookies file.

    Returns:
        (is_valid, expiry_message)
        - is_valid: True if cookies appear valid
        - expiry_message: Description of expiry status
    """
    if not os.path.isfile(cookies_path):
        return (False, "Cookies 文件不存在")

    try:
        with open(cookies_path, 'r', encoding='utf-8') as f:
            content = f.read()

        # Look for SESSDATA (B站 cookies)
        for line in content.split('\n'):
            if line.startswith('#') or not line.strip():
                continue
            parts = line.split('\t')
            if len(parts) >= 7 and parts[5] == 'SESSDATA':
                sessdata = urllib.parse.unquote(parts[6])
                # Format: hash,expiry_timestamp,signature
                tokens = sessdata.split(',')
                if len(tokens) >= 2:
                    try:
                        expiry_ts = int(tokens[1])
                        expiry_date = time.strftime('%Y-%m-%d', time.localtime(expiry_ts))
                        now_ts = time.time()

                        if now_ts > expiry_ts:
                            return (False, f"Cookies 已过期 ({expiry_date})")
                        else:
                            days_left = int((expiry_ts - now_ts) / 86400)
                            return (True, f"Cookies 有效 ({days_left}天后过期)")
                    except ValueError:
                        pass

        # Can't detect expiry, assume valid
        return (True, "Cookies 状态未知")

    except Exception as e:
        return (True, f"无法检查: {e}")
