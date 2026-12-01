#!/usr/bin/env python3w
# -*- coding: utf-8 -*-
"""
我的语音识别助手 · 图形界面版
双击本文件即可打开窗口（需要已安装 Python），无需任何命令行操作。
点"选择文件"或"选择文件夹"→ 点"开始识别"→ 进度实时显示 → 结果生成在原文件旁边。
"""
import importlib.util
import queue
import sys
import threading
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

# 加载同目录下的核心程序 语音转文字.py
CORE = Path(__file__).resolve().parent / "语音转文字.py"
spec = importlib.util.spec_from_file_location("asrcore", CORE)
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)


class App:
    def __init__(self, root):
        self.root = root
        root.title("我的语音识别助手")
        root.geometry("640x460")

        top = tk.Frame(root)
        top.pack(pady=8, fill="x", padx=10)
        tk.Button(top, text="选择文件（可多选）", width=18, command=self.pick_files).pack(side="left", padx=4)
        tk.Button(top, text="选择文件夹（批量）", width=18, command=self.pick_folder).pack(side="left", padx=4)
        tk.Button(top, text="开始识别", width=14, bg="#4CAF50", fg="white",
                  command=self.start).pack(side="left", padx=4)

        self.listbox = tk.Listbox(root, height=5)
        self.listbox.pack(fill="x", padx=10)
        self.files = []

        self.logbox = scrolledtext.ScrolledText(root, state="disabled", font=("Consolas", 10))
        self.logbox.pack(fill="both", expand=True, padx=10, pady=8)

        self.status = tk.Label(root, text="就绪。选择文件后点【开始识别】", anchor="w")
        self.status.pack(fill="x", padx=10, pady=4)

        self.q = queue.Queue()
        root.after(200, self.poll)

    def log(self, msg):
        self.logbox.configure(state="normal")
        self.logbox.insert("end", msg + "\n")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    def poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                self.log(msg)
        except queue.Empty:
            pass
        self.root.after(200, self.poll)

    def pick_files(self):
        paths = filedialog.askopenfilenames(
            title="选择音视频文件",
            filetypes=[("音视频文件", "*.mp4 *.mkv *.mov *.avi *.webm *.flac *.mp3 *.wav *.m4a *.aac *.ts *.wmv"),
                       ("所有文件", "*.*")])
        if paths:
            self.files = list(paths)
            self.refresh_list()

    def pick_folder(self):
        d = filedialog.askdirectory(title="选择文件夹（自动找出里面所有音视频）")
        if d:
            self.files = [str(p) for p in core.collect_inputs([d])]
            self.refresh_list()

    def refresh_list(self):
        self.listbox.delete(0, "end")
        for f in self.files:
            self.listbox.insert("end", f)
        self.status.configure(text=f"已选择 {len(self.files)} 个文件")

    def start(self):
        if not self.files:
            messagebox.showinfo("提示", "请先选择文件或文件夹")
            return
        files = list(self.files)
        self.status.configure(text="识别中，请耐心等待…（长音频耗时更久）")

        class Out:  # 把程序输出引到窗口
            def __init__(s, q): s.q = q
            def write(s, t):
                t = t.strip()
                if t: s.q.put(t)
            def flush(s): pass

        sys.stdout = Out(self.q)
        sys.stderr = Out(self.q)

        def work():
            ok = fail = 0
            ffmpeg = core.find_ffmpeg()
            tmp = Path("_tmp_asr_work"); tmp.mkdir(exist_ok=True)
            for i, f in enumerate(files, 1):
                try:
                    print(f"===== [{i}/{len(files)}] {Path(f).name} =====")
                    core.process_one(Path(f), ffmpeg, tmp)
                    ok += 1
                except Exception as e:
                    print(f"✗ 失败: {Path(f).name} —— {e}")
                    fail += 1
            print(f"===== 全部完成：成功 {ok} 个，失败 {fail} 个 =====")
            self.q.put(("[DONE]", ok, fail))

        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
