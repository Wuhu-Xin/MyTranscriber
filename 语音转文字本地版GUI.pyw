# -*- coding: utf-8 -*-
"""
语音转文字 · 本地离线图形界面版
双击打开 → 选文件/文件夹 → 开始识别。全程本机完成，无次数限制、不会限流。
"""
import importlib.util
import sys
import threading
import time
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

CORE = Path(__file__).resolve().parent / "语音转文字本地版.py"
spec = importlib.util.spec_from_file_location("asrlocal", CORE)
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)


class Out:
    def __init__(self, q):
        self.q = q

    def write(self, t):
        t = t.strip()
        if t:
            self.q.put(t)

    def flush(self):
        pass


class App:
    UI_FONT = ("Microsoft YaHei UI", 10)
    BG = "#f7f8fa"

    def __init__(self, root):
        self.root = root
        root.title("语音识别助手 · 本地离线版")
        root.geometry("880x600")
        root.minsize(780, 520)
        root.configure(bg=self.BG)

        style = ttk.Style()
        try:
            style.theme_use("vista")
        except Exception:
            pass
        style.configure("bar.Horizontal.TProgressbar",
                        troughcolor="#e6e9ef", background="#2f9e44",
                        lightcolor="#37b24d", darkcolor="#2f9e44", thickness=10)
        style.configure("Option.TMenubutton", font=self.UI_FONT, padding=(10, 5))

        # ── 顶部：操作按钮 ─────────────────────────────
        bar = tk.Frame(root, bg=self.BG)
        bar.pack(fill="x", padx=16, pady=(14, 2))

        def flat_btn(parent, text, bg, fg="#1f2430", cmd=None, hover=None):
            b = tk.Button(parent, text=text, command=cmd, font=self.UI_FONT,
                          bg=bg, fg=fg, activebackground=hover or bg,
                          activeforeground=fg, relief="flat", bd=0,
                          padx=18, pady=7, cursor="hand2", highlightthickness=0)
            if hover:
                b.bind("<Enter>", lambda e: b.configure(bg=hover))
                b.bind("<Leave>", lambda e: b.configure(bg=bg))
            return b

        flat_btn(bar, "📂 选择文件", "#e3e8f0", hover="#d5dcea",
                 cmd=self.pick_files).pack(side="left")
        flat_btn(bar, "📁 选择文件夹（批量）", "#e3e8f0", hover="#d5dcea",
                 cmd=self.pick_folder).pack(side="left", padx=(10, 0))
        self.start_btn = flat_btn(bar, "▶  开始识别", "#2f9e44", fg="white",
                                  hover="#37b24d", cmd=self.start)
        self.start_btn.pack(side="left", padx=(14, 0))

        # ── 第二行：模型 / 输出格式 ────────────────────
        opt = tk.Frame(root, bg=self.BG)
        opt.pack(fill="x", padx=16, pady=(4, 10))
        tk.Label(opt, text="模型", bg=self.BG, fg="#5b6472",
                 font=self.UI_FONT).pack(side="left")
        self.model_var = tk.StringVar(value="base（快·推荐）")
        ttk.OptionMenu(opt, self.model_var, self.model_var.get(),
                       "tiny（最快·略糙）", "base（快·推荐）", "small（最准·最慢）",
                       style="Option.TMenubutton").pack(side="left", padx=(8, 24))
        tk.Label(opt, text="输出格式", bg=self.BG, fg="#5b6472",
                 font=self.UI_FONT).pack(side="left")
        self.out_var = tk.StringVar(value="仅TXT")
        ttk.OptionMenu(opt, self.out_var, self.out_var.get(),
                       "仅TXT", "仅SRT", "TXT+SRT",
                       style="Option.TMenubutton").pack(side="left", padx=8)
        tk.Label(opt, text="识别在本机进行 · 不联网 · 不限次数",
                 bg=self.BG, fg="#9aa3b0",
                 font=("Microsoft YaHei UI", 9)).pack(side="right")

        # ── 文件列表 ───────────────────────────────────
        list_wrap = tk.Frame(root, bg="white", highlightthickness=1,
                             highlightbackground="#dfe3ea")
        list_wrap.pack(fill="x", padx=16)
        self.listbox = tk.Listbox(list_wrap, height=5,
                                  font=("Microsoft YaHei UI", 9),
                                  bg="white", fg="#2b3240", relief="flat",
                                  highlightthickness=0, activestyle="none",
                                  selectbackground="#e7f0ff")
        sb = ttk.Scrollbar(list_wrap, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=sb.set)
        self.listbox.pack(side="left", fill="both", expand=True, padx=(2, 0), pady=2)
        sb.pack(side="right", fill="y", padx=(0, 2), pady=2)

        # ── 进度条 ─────────────────────────────────────
        self.pb = ttk.Progressbar(root, maximum=1, value=0,
                                  style="bar.Horizontal.TProgressbar")
        self.pb.pack(fill="x", padx=16, pady=(12, 0))

        # ── 状态栏（先占住底部，再放日志区） ───────────
        self.status = tk.Label(root, text="就绪 · 请选择文件或文件夹", anchor="w",
                               bg="#eef0f4", fg="#3c4453",
                               font=self.UI_FONT, padx=14, pady=7)
        self.status.pack(fill="x", side="bottom")

        # ── 日志区 ─────────────────────────────────────
        self.logbox = scrolledtext.ScrolledText(
            root, state="disabled", font=("Microsoft YaHei UI", 9),
            bg="white", fg="#2b3240", relief="flat",
            highlightthickness=1, highlightbackground="#dfe3ea",
            padx=10, pady=6)
        self.logbox.tag_configure("ok", foreground="#2f9e44")
        self.logbox.tag_configure("err", foreground="#e03131")
        self.logbox.tag_configure("head", foreground="#1c7ed6")
        self.logbox.tag_configure("dim", foreground="#9aa3b0")
        self.logbox.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        self.q = __import__("queue").Queue()
        root.after(200, self.poll)

        # 进度状态（工作线程只写这些简单变量，主线程每 200ms 读取刷新）
        self.cur_prog = 0.0      # 当前文件进度 0~1
        self.done_count = 0      # 已处理完的文件数
        self.total_n = 0         # 总文件数
        self.current_name = ""
        self.worker = None
        self.start_time = None
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    def log(self, msg):
        self.logbox.configure(state="normal")
        tag = ()
        if "✔" in msg:
            tag = ("ok",)
        elif msg.startswith("✗") or ("失败" in msg and "失败 0" not in msg):
            tag = ("err",)
        elif msg.startswith("====="):
            tag = ("head",)
        elif msg.startswith("↷") or msg.startswith("▶"):
            tag = ("dim",)
        self.logbox.insert("end", msg + "\n", tag)
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    def poll(self):
        try:
            while True:
                self.log(self.q.get_nowait())
        except Exception:
            pass
        # 刷新进度条：总进度 =（完成数 + 当前文件进度）/ 总数
        if self.total_n:
            overall = (self.done_count + self.cur_prog) / self.total_n
            self.pb.configure(value=overall)
            elapsed = time.time() - self.start_time if self.start_time else 0
            eta = ""
            if overall > 0.01:
                remain = elapsed / overall * (1 - overall)
                eta = f" · 预计剩余约 {int(remain // 60)} 分 {int(remain % 60)} 秒"
            if self.worker and self.worker.is_alive():
                self.status.configure(text=(
                    f"总进度 {overall * 100:.1f}%（{self.done_count}/{self.total_n}）"
                    f" · 当前: {self.current_name} {self.cur_prog * 100:.0f}%{eta}"))
                self.start_btn.configure(state="disabled", text="识别中…",
                                         bg="#9acdb0")
            elif self.total_n and self.done_count >= self.total_n:
                self.start_btn.configure(state="normal", text="▶  开始识别",
                                         bg="#2f9e44")
                self.status.configure(
                    text=f"✅ 全部完成 · 共 {self.total_n} 个文件，输出格式：{self.out_var.get()}")
        else:
            self.start_btn.configure(state="normal", text="▶  开始识别",
                                     bg="#2f9e44")
        self.root.after(200, self.poll)

    def pick_files(self):
        paths = filedialog.askopenfilenames(
            title="选择音视频文件",
            filetypes=[("音视频文件", "*.mp4 *.mkv *.mov *.avi *.webm *.flac *.mp3 *.wav *.m4a *.aac *.ts *.wmv"),
                       ("所有文件", "*.*")])
        if paths:
            self.files = list(paths)
            self.refresh()

    def pick_folder(self):
        d = filedialog.askdirectory(title="选择文件夹")
        if d:
            self.files = [str(p) for p in core.collect_inputs([d])]
            self.refresh()

    def refresh(self):
        self.listbox.delete(0, "end")
        for f in self.files:
            self.listbox.insert("end", f)
        self.status.configure(text=f"已选择 {len(self.files)} 个文件")

    def start(self):
        if not getattr(self, "files", None):
            messagebox.showinfo("提示", "请先选择文件或文件夹")
            return
        size = self.model_var.get().split("（")[0]
        if size != getattr(self, "_last_size", None):
            core._model = None          # 换模型时清掉缓存
            core.MODEL_SIZE = size
            self._last_size = size
        # 输出格式：仅TXT / 仅SRT / TXT+SRT
        out_choice = self.out_var.get()
        core.OUT_FORMAT = {"仅TXT": "txt", "仅SRT": "srt"}.get(out_choice, "both")
        files = list(self.files)
        self.status.configure(text="识别中…（首次会加载模型，之后离线可用）")
        self.cur_prog = 0.0
        self.done_count = 0
        self.total_n = len(files)
        self.start_time = time.time()
        sys.stdout = Out(self.q)
        sys.stderr = Out(self.q)

        def work():
            import struct
            if struct.calcsize("P") == 4:
                self.q.put("✗ 当前是 32 位 Python，语音引擎只支持 64 位，无法安装。")
                self.q.put("请关闭本窗口，改为双击文件夹里的「启动语音助手.bat」！")
                self.q.put("===== 全部完成：成功 0 个，失败 1 个 =====")
                return
            # 引擎自愈：没有就用 GUI 自己的 Python 自动安装（解决多 Python 环境装错位置的问题）
            try:
                import faster_whisper  # noqa: F401
            except ImportError:
                self.q.put("未检测到识别引擎，正在用当前 Python 自动安装（约1~2分钟）...")
                import subprocess
                base = [sys.executable, "-m", "pip", "install", "faster-whisper",
                        "-i", "https://pypi.tuna.tsinghua.edu.cn/simple"]
                r = subprocess.run(base, capture_output=True, text=True)
                # 新版 Python（PEP 668）会要求解除系统包保护才能装，自动重试
                if "externally-managed" in (r.stdout or "") + (r.stderr or ""):
                    self.q.put("检测到新版 Python 保护机制，改用安全隔离方式安装...")
                    r = subprocess.run(base + ["--break-system-packages"],
                                       capture_output=True, text=True)
                try:
                    import faster_whisper  # noqa: F401
                    self.q.put("✔ 引擎安装成功！")
                except ImportError:
                    tail = (r.stdout or "") + (r.stderr or "")
                    tail = tail.strip().splitlines()[-3:] if tail.strip() else ["未知原因"]
                    for line in tail:
                        self.q.put("安装详情: " + line)
                    self.q.put("✗ 引擎自动安装失败，请截图这几行反馈")
                    self.q.put("===== 全部完成：成功 0 个，失败 1 个 =====")
                    return
            ffmpeg = core.find_ffmpeg()
            if not ffmpeg:
                self.q.put("✗ 未找到 ffmpeg（音视频解码器），无法转换音频。")
                self.q.put("解决方法：在本文件夹的地址栏输入 cmd 回车，然后执行：")
                self.q.put(r"    C:\Users\Admin\anaconda3\python.exe -m pip install imageio-ffmpeg -i https://pypi.tuna.tsinghua.edu.cn/simple")
                self.q.put("装好后重新点「开始识别」即可。")
                self.q.put("===== 全部完成：成功 0 个，失败 1 个 =====")
                return
            self.q.put(f"✔ 使用解码器: {ffmpeg}")
            tmp = Path("_tmp_asr_work"); tmp.mkdir(exist_ok=True)
            ok = fail = 0
            for i, f in enumerate(files, 1):
                self.current_name = Path(f).name
                self.cur_prog = 0.0
                self.q.put(f"===== [{i}/{len(files)}] {Path(f).name} =====")
                if core.outputs_exist(Path(f)):
                    self.q.put("↷ 已有对应格式的转录结果，跳过（删除它可强制重跑）")
                    self.done_count += 1
                    self.cur_prog = 0.0
                    continue
                try:
                    core.process_one(
                        Path(f), ffmpeg, tmp,
                        progress=lambda v: setattr(self, "cur_prog", v))
                    ok += 1
                except Exception as e:  # noqa: BLE001
                    self.q.put(f"✗ 失败: {Path(f).name} —— {e}")
                    fail += 1
                self.done_count += 1
                self.cur_prog = 0.0
            self.q.put(f"===== 全部完成：成功 {ok} 个，失败 {fail} 个 =====")

        self.worker = threading.Thread(target=work, daemon=True).start()

    def on_close(self):
        if self.worker and self.worker.is_alive():
            go = messagebox.askyesno(
                "正在识别中",
                "还有文件正在识别，现在退出将丢失当前文件的进度。\n\n"
                "（已完成的文件字幕都已保存）\n\n确定要退出吗？")
            if not go:
                return
        self.root.destroy()


if __name__ == "__main__":
    import struct
    root = tk.Tk()
    App(root)

    def startup_hint():
        if struct.calcsize("P") == 4:
            messagebox.showwarning(
                "Python 位数不对",
                "当前是用【32 位 Python】打开的，语音引擎装不上、无法识别。\n\n"
                "请关闭本窗口，改为双击文件夹里的「启动语音助手.bat」，\n"
                "它会自动用已装好引擎的 64 位 Anaconda 启动本工具。")
        else:
            messagebox.showinfo(
                "本地离线版",
                "识别在自己电脑上完成：不联网、不会被限流。\n\n"
                "使用方法：\n"
                "1. 选文件或文件夹 → 选好「模型」和「输出格式」→ 点「开始识别」；\n"
                "2. 已转录过的文件会自动跳过，中断后重跑即可续上；\n"
                "3. 进度条下方会显示总进度和预计剩余时间。\n\n"
                "提示：日常建议双击「启动语音助手.bat」打开本工具。")

    root.after(300, startup_hint)
    root.mainloop()
