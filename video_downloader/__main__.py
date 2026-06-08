# video_downloader/__main__.py
"""Entry point for running the video downloader as a package."""

import tkinter as tk
from .gui import VideoDownloaderApp
import os


def main():
    """Main entry point."""
    root = tk.Tk()
    # Use current directory as base dir
    base_dir = os.getcwd()
    app = VideoDownloaderApp(root, base_dir)
    root.mainloop()


if __name__ == "__main__":
    main()