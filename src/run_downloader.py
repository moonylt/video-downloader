# run_downloader.py
"""Standalone entry point for PyInstaller packaging."""

import tkinter as tk
import os
import sys

# Add the directory to path for imports when running as executable
if hasattr(sys, '_MEIPASS'):
    sys.path.insert(0, sys._MEIPASS)

from video_downloader.gui import VideoDownloaderApp


def main():
    """Main entry point."""
    root = tk.Tk()
    # Use executable directory as base dir
    if hasattr(sys, '_MEIPASS'):
        base_dir = os.path.dirname(sys.executable)
    else:
        base_dir = os.getcwd()
    app = VideoDownloaderApp(root, base_dir)
    root.mainloop()


if __name__ == "__main__":
    main()