# video_downloader/gui.py
"""Tkinter GUI for video downloader."""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading
import time
import os
import glob

from .cookies_utils import CookiesManager, check_cookies_expiry
from .downloader import Downloader, DownloadTask, DownloadResult, QualityLevel, check_ytdlp_available, fetch_video_title, fetch_available_formats
from .info_utils import extract_video_info, VideoInfo, check_ffprobe_available


# Quality level display names
QUALITY_NAMES = {
    QualityLevel.BEST: "自动最优",
    QualityLevel.HIGH: "高 (1080p)",
    QualityLevel.MEDIUM: "中 (720p)",
    QualityLevel.LOW: "低 (480p)",
}

# Status markers
STATUS_PENDING = ""
STATUS_DOWNLOADING = "🔵"
STATUS_SUCCESS = "✅"
STATUS_FAILED = "❌"
STATUS_CANCELLED = "⏹️"


class VideoDownloaderApp:
    """Main application window."""

    def __init__(self, root: tk.Tk, base_dir: str = None):
        """
        Initialize the application.

        Args:
            root: Tkinter root window.
            base_dir: Base directory for cookies detection and file operations.
        """
        self.root = root
        self.base_dir = base_dir or os.getcwd()

        # Initialize components
        self.cookies_manager = CookiesManager(self.base_dir)
        self.downloader = Downloader()

        # Task list
        self.tasks: list[DownloadTask] = []
        self.current_task_index: int = -1

        # Settings
        self.output_dir: str = self.base_dir
        self.quality_level: QualityLevel = QualityLevel.BEST

        # State
        self.is_downloading: bool = False
        self.download_thread: threading.Thread = None
        self.start_time: float = 0
        self.success_count: int = 0
        self.failed_count: int = 0

        # Check dependencies
        self._check_dependencies()

        # Build UI
        self._setup_window()
        self._build_ui()
        self._update_cookies_status()

    def _check_dependencies(self) -> None:
        """Check if required tools are available."""
        missing = []
        if not check_ytdlp_available():
            missing.append("yt-dlp")
        if not check_ffprobe_available():
            missing.append("ffmpeg/ffprobe")

        if missing:
            messagebox.showerror(
                "缺少依赖",
                f"以下工具未安装:\n{', '.join(missing)}\n\n请安装后再运行程序。"
            )

    def _setup_window(self) -> None:
        """Configure the main window."""
        self.root.title("视频下载器")
        self.root.geometry("600x500")
        self.root.minsize(500, 400)

        # Center window on screen
        self.root.update_idletasks()
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        x = (self.root.winfo_screenwidth() // 2) - (width // 2)
        y = (self.root.winfo_screenheight() // 2) - (height // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def _build_ui(self) -> None:
        """Build the complete UI layout."""
        # Main frame with padding
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)

        # === URL Input Section ===
        input_frame = ttk.LabelFrame(main_frame, text="URL输入", padding="5")
        input_frame.pack(fill=tk.X, pady=(0, 5))

        self.url_entry = ttk.Entry(input_frame, width=50)
        self.url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        self.url_entry.bind("<Return>", lambda e: self._add_url())

        add_btn = ttk.Button(input_frame, text="添加URL", command=self._add_url)
        add_btn.pack(side=tk.RIGHT)

        # === Task List Section ===
        list_frame = ttk.LabelFrame(main_frame, text="待下载列表", padding="5")
        list_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 5))

        # Listbox with scrollbar
        list_container = ttk.Frame(list_frame)
        list_container.pack(fill=tk.BOTH, expand=True)

        self.task_listbox = tk.Listbox(list_container, height=6, selectmode=tk.SINGLE)
        self.task_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        scrollbar = ttk.Scrollbar(list_container, orient=tk.VERTICAL, command=self.task_listbox.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.task_listbox.config(yscrollcommand=scrollbar.set)

        clear_btn = ttk.Button(list_frame, text="清空列表", command=self._clear_list)
        clear_btn.pack(anchor=tk.W, pady=(5, 0))

        # === Settings Section ===
        settings_frame = ttk.LabelFrame(main_frame, text="设置", padding="5")
        settings_frame.pack(fill=tk.X, pady=(0, 5))

        # Cookies row
        cookies_row = ttk.Frame(settings_frame)
        cookies_row.pack(fill=tk.X, pady=2)

        ttk.Label(cookies_row, text="Cookies:").pack(side=tk.LEFT)
        self.cookies_status_label = ttk.Label(cookies_row, text="")
        self.cookies_status_label.pack(side=tk.LEFT, padx=(5, 10))

        cookies_btn = ttk.Button(cookies_row, text="更换文件", command=self._select_cookies)
        cookies_btn.pack(side=tk.RIGHT)

        # Output directory row
        output_row = ttk.Frame(settings_frame)
        output_row.pack(fill=tk.X, pady=2)

        ttk.Label(output_row, text="保存位置:").pack(side=tk.LEFT)

        self.output_label = ttk.Label(output_row, text=self.output_dir, width=40)
        self.output_label.pack(side=tk.LEFT, padx=(5, 0))

        output_btn = ttk.Button(output_row, text="选择...", command=self._select_output_dir)
        output_btn.pack(side=tk.RIGHT)

        # === Progress Section ===
        progress_frame = ttk.LabelFrame(main_frame, text="进度", padding="5")
        progress_frame.pack(fill=tk.X, pady=(0, 5))

        self.progress_bar = ttk.Progressbar(progress_frame, length=100, mode="determinate")
        self.progress_bar.pack(fill=tk.X)

        self.progress_percent_label = ttk.Label(progress_frame, text="等待开始...")
        self.progress_percent_label.pack(anchor=tk.CENTER)

        self.current_task_label = ttk.Label(progress_frame, text="")
        self.current_task_label.pack(anchor=tk.W)

        # === Action Buttons ===
        action_frame = ttk.Frame(main_frame)
        action_frame.pack(fill=tk.X, pady=(5, 0))

        self.start_btn = ttk.Button(action_frame, text="开始下载", command=self._start_download)
        self.start_btn.pack(side=tk.RIGHT, padx=(5, 0))

        self.cancel_btn = ttk.Button(action_frame, text="取消", command=self._cancel_download, state=tk.DISABLED)
        self.cancel_btn.pack(side=tk.RIGHT)

    def _add_url(self) -> None:
        """Add URL to the task list with title pre-fetch."""
        url = self.url_entry.get().strip()
        if not url:
            return

        # Basic URL validation
        if "bilibili.com" not in url and "youtube.com" not in url and "youtu.be" not in url:
            messagebox.showwarning("提示", "请输入有效的 YouTube 或 Bilibili 链接")
            return

        # Create task with placeholder title
        task = DownloadTask(url, title="正在获取标题...")
        self.tasks.append(task)
        self._update_task_list()

        # Clear entry
        self.url_entry.delete(0, tk.END)

        # Fetch title in background thread
        cookies_path = self.cookies_manager.cookies_path if self.cookies_manager.has_cookies() else None

        def fetch_and_update():
            title = fetch_video_title(url, cookies_path)
            if title:
                task.title = title
            else:
                task.title = "未知 (获取失败)"
            # Update UI from main thread
            self.root.after(0, self._update_task_list)

        threading.Thread(target=fetch_and_update, daemon=True).start()

    def _clear_list(self) -> None:
        """Clear all tasks from the list."""
        if self.is_downloading:
            messagebox.showwarning("提示", "下载进行中，无法清空列表")
            return

        self.tasks.clear()
        self._update_task_list()

    def _update_task_list(self) -> None:
        """Refresh the task listbox display."""
        self.task_listbox.delete(0, tk.END)
        for i, task in enumerate(self.tasks):
            status_marker = self._get_status_marker(task.status)
            display = f"{i+1}. {status_marker} {task.title}"
            self.task_listbox.insert(tk.END, display)

    def _get_status_marker(self, status: DownloadResult) -> str:
        """Get status marker for display."""
        if status is None:
            return STATUS_PENDING
        elif status == DownloadResult.SUCCESS:
            return STATUS_SUCCESS
        elif status == DownloadResult.FAILED:
            return STATUS_FAILED
        elif status == DownloadResult.CANCELLED:
            return STATUS_CANCELLED
        return STATUS_DOWNLOADING

    def _select_cookies(self) -> None:
        """Select a cookies file and verify validity."""
        if self.cookies_manager.select_cookies_file():
            # Verify cookies validity
            if self.cookies_manager.cookies_path:
                is_valid, expiry_msg = check_cookies_expiry(self.cookies_manager.cookies_path)
                if not is_valid:
                    messagebox.showwarning("Cookies 过期", expiry_msg or "Cookies 已过期，可能无法下载高清画质")
                elif expiry_msg and "天后过期" in expiry_msg:
                    # Show remaining days but allow to continue
                    pass
            self._update_cookies_status()

    def _update_cookies_status(self) -> None:
        """Update cookies status label with expiry info."""
        base_text = self.cookies_manager.get_status_text()
        if self.cookies_manager.cookies_path:
            is_valid, expiry_msg = check_cookies_expiry(self.cookies_manager.cookies_path)
            if expiry_msg:
                base_text = base_text.replace("✓", f"({expiry_msg})")
        self.cookies_status_label.config(text=base_text)

    def _select_output_dir(self) -> None:
        """Select output directory."""
        selected = filedialog.askdirectory(
            title="选择保存目录",
            initialdir=self.output_dir
        )
        if selected:
            self.output_dir = selected
            self.output_label.config(text=selected)

    def _start_download(self) -> None:
        """Start downloading - show format selection dialog first."""
        if self.is_downloading:
            return

        if not self.tasks:
            messagebox.showwarning("提示", "请先添加要下载的URL")
            return

        # Check cookies first - remind user to select if not set
        if not self.cookies_manager.has_cookies():
            result = messagebox.askyesnocancel("Cookies 未设置",
                "未设置 Cookies 文件，可能无法下载 B站 高清画质。\n\n是否现在选择 Cookies 文件？\n（选'否'继续下载，选'取消'返回）")
            if result is True:  # Yes - select cookies
                self._select_cookies()
                if not self.cookies_manager.has_cookies():
                    return
            elif result is None:  # Cancel
                return
            # No - continue without cookies

        # Ask for output directory if not set
        if not self.output_dir:
            self._select_output_dir()
            if not self.output_dir:
                return

        # Check cookies expiry and VIP status
        cookies_path = self.cookies_manager.cookies_path if self.cookies_manager.has_cookies() else None
        if cookies_path:
            is_valid, expiry_msg = check_cookies_expiry(cookies_path)
            if not is_valid:
                messagebox.showwarning("Cookies 过期", expiry_msg or "Cookies 已过期，可能无法下载高清画质")

        # Find first pending task
        pending_tasks = [t for t in self.tasks if t.status is None]
        if not pending_tasks:
            messagebox.showinfo("提示", "所有任务已完成")
            return

        # Show format selection dialog for first task
        first_task = pending_tasks[0]
        self._show_format_dialog(first_task)

    def _show_format_dialog(self, task: DownloadTask) -> None:
        """Show dialog to select video/audio quality."""
        self.current_task_label.config(text="正在获取可用格式...")

        cookies_path = self.cookies_manager.cookies_path if self.cookies_manager.has_cookies() else None

        def fetch_and_show():
            formats = fetch_available_formats(task.url, cookies_path)
            self.root.after(0, lambda: self._display_format_dialog(task, formats))

        threading.Thread(target=fetch_and_show, daemon=True).start()

    def _display_format_dialog(self, task: DownloadTask, formats) -> None:
        """Display the format selection dialog."""
        # Create dialog
        dialog = tk.Toplevel(self.root)
        dialog.title("选择画质和音质")
        dialog.geometry("450x350")
        dialog.transient(self.root)
        dialog.grab_set()

        # Center dialog
        dialog.update_idletasks()
        x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
        y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
        dialog.geometry(f"+{x}+{y}")

        # Title label
        ttk.Label(dialog, text=f"视频: {task.title[:50]}...", wraplength=400).pack(pady=(10, 5))

        # Check VIP status - if max quality is below 1080p, warn user
        vip_warning = None
        if formats and formats.video_formats:
            max_height = max(vf.height for vf in formats.video_formats)
            if max_height < 1080:
                vip_warning = "⚠️ 当前最高画质仅为{}p，可能非会员无法获取1080p+画质".format(max_height)

        # VIP warning label
        if vip_warning:
            warning_label = ttk.Label(dialog, text=vip_warning, foreground="red")
            warning_label.pack(pady=(0, 5))

        # Video quality frame
        video_frame = ttk.LabelFrame(dialog, text="视频画质", padding="5")
        video_frame.pack(fill=tk.X, padx=10, pady=5)

        if formats and formats.video_formats:
            video_options = []
            self.video_format_map = {}
            # Sort by filesize (largest first), then by bitrate, then by height
            sorted_formats = sorted(formats.video_formats[:15],
                key=lambda f: (f.filesize or 0, f.bitrate or 0, f.height), reverse=True)
            for vf in sorted_formats[:10]:
                # Build display text with height, bitrate, filesize
                height_label = f"{vf.height}p" if vf.height else "未知"
                bitrate_str = ""
                if vf.bitrate:
                    if vf.bitrate >= 1000:
                        bitrate_str = f"{vf.bitrate/1000:.1f}Mbps"
                    else:
                        bitrate_str = f"{vf.bitrate}Kbps"
                filesize_str = ""
                if vf.filesize:
                    if vf.filesize >= 1024*1024*1024:
                        filesize_str = f"{vf.filesize/(1024*1024*1024):.1f}GB"
                    elif vf.filesize >= 1024*1024:
                        filesize_str = f"{vf.filesize/(1024*1024):.0f}MB"
                    else:
                        filesize_str = f"{vf.filesize/1024:.0f}KB"
                # Format: "4K HEVC 15Mbps ~500MB"
                codec_short = vf.vcodec.split('.')[0].upper()[:4] if vf.vcodec and vf.vcodec != "none" else ""
                option_text = f"{height_label} {codec_short} {bitrate_str} {filesize_str}".strip()
                video_options.append(option_text)
                self.video_format_map[option_text] = vf.format_id
        else:
            video_options = ["最高画质", "高 (1080p)", "中 (720p)", "低 (480p)"]
            self.video_format_map = {"最高画质": "bestvideo+bestaudio", "高 (1080p)": "bv*[height<=1080]+ba", "中 (720p)": "bv*[height<=720]+ba", "低 (480p)": "bv*[height<=480]+ba"}

        # Default to first (highest quality) option
        self.selected_video = tk.StringVar(value=video_options[0])
        video_combo = ttk.Combobox(video_frame, textvariable=self.selected_video, values=video_options, state="readonly", width=40)
        video_combo.pack(pady=2)

        # Audio quality frame
        audio_frame = ttk.LabelFrame(dialog, text="音频音质", padding="5")
        audio_frame.pack(fill=tk.X, padx=10, pady=5)

        if formats and formats.audio_formats:
            audio_options = []
            self.audio_format_map = {}
            # Sort by filesize (largest first), then by bitrate descending
            sorted_audio = sorted(formats.audio_formats[:10],
                key=lambda f: (f.filesize or 0, f.bitrate or 0), reverse=True)
            for af in sorted_audio[:5]:
                # Build display text with codec, bitrate, filesize
                codec = af.acodec.upper()[:4] if af.acodec and af.acodec != "none" else "AUDIO"
                bitrate_str = ""
                if af.bitrate:
                    if af.bitrate >= 1000:
                        bitrate_str = f"{af.bitrate/1000:.1f}Mbps"
                    else:
                        bitrate_str = f"{af.bitrate}Kbps"
                filesize_str = ""
                if af.filesize:
                    if af.filesize >= 1024*1024:
                        filesize_str = f"{af.filesize/(1024*1024):.0f}MB"
                    else:
                        filesize_str = f"{af.filesize/1024:.0f}KB"
                # Format: "AAC 320Kbps ~15MB"
                option_text = f"{codec} {bitrate_str} {filesize_str}".strip()
                audio_options.append(option_text)
                self.audio_format_map[option_text] = af.format_id
        else:
            audio_options = ["最高音质", "高品质", "中品质"]
            self.audio_format_map = {"最高音质": "bestaudio", "高品质": "ba", "中品质": "ba"}

        self.selected_audio = tk.StringVar(value=audio_options[0])
        audio_combo = ttk.Combobox(audio_frame, textvariable=self.selected_audio, values=audio_options, state="readonly", width=40)
        audio_combo.pack(pady=2)

        # Buttons
        btn_frame = ttk.Frame(dialog)
        btn_frame.pack(pady=15)

        def on_confirm():
            dialog.destroy()
            self._apply_format_selection(task, formats)

        def on_default():
            dialog.destroy()
            task.selected_format = None
            self._start_batch_download()

        ttk.Button(btn_frame, text="确定", command=on_confirm).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="使用默认", command=on_default).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="取消", command=dialog.destroy).pack(side=tk.LEFT, padx=5)

    def _apply_format_selection(self, task: DownloadTask, formats) -> None:
        """Apply selected formats and start download."""
        video_sel = self.selected_video.get()
        audio_sel = self.selected_audio.get()

        video_id = self.video_format_map.get(video_sel)
        audio_id = self.audio_format_map.get(audio_sel)

        # Build format string
        if video_id and audio_id:
            task.selected_format = f"{video_id}+{audio_id}/best"
        elif video_id:
            task.selected_format = f"{video_id}+bestaudio/best"
        elif audio_id:
            task.selected_format = f"bestvideo+{audio_id}/best"
        else:
            task.selected_format = "bestvideo+bestaudio/best"

        self._start_batch_download()

    def _start_batch_download(self) -> None:
        """Initialize counters and start batch download."""
        self.success_count = 0
        self.failed_count = 0
        self.start_time = time.time()
        self.current_task_index = 0

        self.is_downloading = True
        self.start_btn.config(state=tk.DISABLED)
        self.cancel_btn.config(state=tk.NORMAL)

        self._download_next()

    def _download_next(self) -> None:
        """Download the next task in sequence."""
        # Use while loop to skip completed/failed tasks without recursion
        while self.current_task_index < len(self.tasks):
            if not self.is_downloading:
                return

            task = self.tasks[self.current_task_index]

            # Skip already completed/failed tasks
            if task.status in (DownloadResult.SUCCESS, DownloadResult.FAILED):
                self.current_task_index += 1
                continue

            # Reset progress bar before starting new task
            self.progress_bar["value"] = 0
            self.progress_percent_label.config(text="准备下载...")

            # Found a pending task - start download
            self._update_task_list()
            self.current_task_label.config(text=f"正在下载: {task.title}")

            # Get cookies path
            cookies_path = self.cookies_manager.cookies_path if self.cookies_manager.has_cookies() else None

            # Start download in thread
            self.download_thread = self.downloader.download_threaded(
                task=task,
                output_dir=self.output_dir,
                cookies_path=cookies_path,
                quality=self.quality_level,
                progress_callback=self._on_progress,
                title_callback=self._on_title_extracted,
                complete_callback=self._on_download_complete
            )
            return  # Wait for callback to trigger next

        # All tasks done
        self._finish_batch()

    def _on_progress(self, percent: int, status: str) -> None:
        """Update progress display."""
        self.root.after(0, lambda: self._update_progress_ui(percent, status))

    def _update_progress_ui(self, percent: int, status: str) -> None:
        """Update progress UI elements."""
        self.progress_bar["value"] = percent
        self.progress_percent_label.config(text=status)

    def _on_title_extracted(self, title: str) -> None:
        """Update when title is extracted."""
        self.root.after(0, lambda: self.current_task_label.config(text=f"正在下载: {title}"))

    def _on_download_complete(self, result: DownloadResult) -> None:
        """Handle single download completion."""
        self.root.after(0, lambda: self._handle_download_complete(result))

    def _handle_download_complete(self, result: DownloadResult) -> None:
        """Process download result."""
        # Guard against race with cancel - if cancelled, don't process
        if not self.is_downloading:
            return

        task = self.tasks[self.current_task_index]

        if result == DownloadResult.SUCCESS:
            self.success_count += 1
            # Reset progress before showing info
            self.progress_bar["value"] = 0
            self.progress_percent_label.config(text="下载完成")
            self.current_task_label.config(text="")
            # Show video info
            self._show_video_info(task)
        elif result == DownloadResult.FAILED:
            self.failed_count += 1
            # Reset progress on failure
            self.progress_bar["value"] = 0
            self.progress_percent_label.config(text="下载失败")
            messagebox.showerror("下载失败", f"{task.title}\n错误: {task.error_message or '未知错误'}")
        elif result == DownloadResult.CANCELLED:
            self._finish_batch()
            return

        # Move to next task
        self.current_task_index += 1
        self._update_task_list()

        if self.is_downloading:
            self._download_next()

    def _cancel_download(self) -> None:
        """Cancel current download."""
        if not self.is_downloading:
            return

        self.downloader.cancel()
        self.is_downloading = False
        self._finish_batch()

    def _finish_batch(self) -> None:
        """Finish batch download and show summary."""
        self.is_downloading = False

        # Update UI state
        self.start_btn.config(state=tk.NORMAL)
        self.cancel_btn.config(state=tk.DISABLED)
        self.progress_bar["value"] = 0
        self.progress_percent_label.config(text="等待开始...")
        self.current_task_label.config(text="")

        # Show summary if any downloads completed
        if self.success_count > 0 or self.failed_count > 0:
            elapsed = time.time() - self.start_time
            elapsed_text = self._format_elapsed(elapsed)

            summary = f"批量下载完成\n\n成功: {self.success_count} 个\n失败: {self.failed_count} 个\n总耗时: {elapsed_text}"

            messagebox.showinfo("下载完成", summary)

        self._update_task_list()

    def _format_elapsed(self, seconds: float) -> str:
        """Format elapsed time."""
        if seconds < 60:
            return f"{int(seconds)}秒"
        minutes = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{minutes}分{secs}秒"

    def _show_video_info(self, task: DownloadTask) -> None:
        """Show video info popup."""
        # Find the output file if not set
        if not task.output_path:
            # Try to find the downloaded file in output directory
            # Look for files matching the video ID pattern
            pattern = os.path.join(self.output_dir, f"*[{task.url.split('/')[-1].split('?')[0]}]*.mp4")
            files = glob.glob(pattern)
            if files:
                task.output_path = files[0]
            else:
                # Try another pattern based on yt-dlp output naming
                files = glob.glob(os.path.join(self.output_dir, "*.mp4"))
                if files:
                    # Get the most recently modified mp4 file
                    task.output_path = max(files, key=os.path.getmtime)

        if not task.output_path or not os.path.isfile(task.output_path):
            messagebox.showinfo("下载完成", f"{task.title}\n下载成功，但无法找到输出文件")
            return

        info = extract_video_info(task.output_path)
        if info:
            # Create info window
            info_window = tk.Toplevel(self.root)
            info_window.title("下载完成 - 视频信息")
            info_window.geometry("400x350")
            info_window.transient(self.root)

            # Info text
            text = tk.Text(info_window, wrap=tk.WORD, padx=10, pady=10)
            text.pack(fill=tk.BOTH, expand=True)
            text.insert(tk.END, str(info))
            text.config(state=tk.DISABLED)

            # Close button
            close_btn = ttk.Button(info_window, text="关闭", command=info_window.destroy)
            close_btn.pack(pady=10)
        else:
            messagebox.showinfo("下载完成", f"{task.title}\n文件: {os.path.basename(task.output_path)}\n无法获取详细信息")
