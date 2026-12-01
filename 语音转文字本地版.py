#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
语音转文字 · 本地离线版（faster-whisper 引擎）
识别完全在本机进行，不联网、无次数限制、不会被限流。
用法（与在线版一致）：
    python 语音转文字本地版.py 文件1.mp4 文件2.mp3 ...
    python 语音转文字本地版.py 某个文件夹
输出：与原文件同名的 .srt + .txt（txt 每条字幕一行）
"""
import json
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

# 国内网络自动使用镜像下载模型（对已能直连的用户无影响）
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

AUDIO_EXT = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".flac", ".mp3",
             ".wav", ".m4a", ".aac", ".ts", ".wmv"}

# 识别质量与速度档位：tiny(最快) < base < small(推荐) < medium < large-v3(最准最慢)
# 可用环境变量 ASR_MODEL 临时覆盖（如 ASR_MODEL=base）
MODEL_SIZE = os.environ.get("ASR_MODEL", "small")
# 解码束宽：1=贪婪（最快，口语转写够用），5=默认（更准更慢）；ASR_BEAM 可覆盖
BEAM_SIZE = int(os.environ.get("ASR_BEAM", "1"))
# 输出格式：txt / srt / both；ASR_OUT 可覆盖（GUI 会动态修改此值）
OUT_FORMAT = os.environ.get("ASR_OUT", "txt")


def outputs_exist(path, fmt=None):
    """按当前输出格式判断该文件是否已转录过（断点续跑用）。"""
    fmt = fmt or OUT_FORMAT
    has_txt = path.with_suffix(".txt").exists()
    has_srt = path.with_suffix(".srt").exists()
    if fmt == "srt":
        return has_srt
    if fmt == "both":
        return has_txt and has_srt
    return has_txt

_model = None


def load_model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        # 多进程并行时用 ASR_THREADS 限制每个进程的线程数（如 3 进程 × 7 线程跑满 22 核）
        threads = int(os.environ.get("ASR_THREADS", "0")) or max(4, os.cpu_count() or 4)
        local_dir = Path(__file__).resolve().parent / "models" / f"faster-whisper-{MODEL_SIZE}"
        if (local_dir / "model.bin").exists():
            print(f"▶ 正在加载内置模型 {MODEL_SIZE}（离线，无需下载，CPU {threads} 线程）...")
            _model = WhisperModel(str(local_dir), device="cpu", compute_type="int8",
                                  cpu_threads=threads)
        else:
            print(f"▶ 正在加载本地模型 {MODEL_SIZE}（首次运行会自动下载，之后直接离线用）...")
            _model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8",
                                  cpu_threads=threads)
    return _model


def find_ffmpeg():
    # 1) PATH 里的 ffmpeg
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
        return "ffmpeg"
    except Exception:
        pass
    # 2) 脚本同目录的 ffmpeg.exe
    local = Path(__file__).resolve().parent / "ffmpeg.exe"
    if local.exists():
        return str(local)
    # 3) pip 包 imageio-ffmpeg 自带的静态 ffmpeg（推荐，装一次永久离线可用）
    try:
        import imageio_ffmpeg  # noqa: F401
        bin_path = imageio_ffmpeg.get_ffmpeg_exe()
        if bin_path and Path(bin_path).exists():
            return bin_path
    except Exception:
        pass
    return None


def to_mono16k(src, ffmpeg_bin, tmp_dir):
    out = tmp_dir / (src.stem + "_16k.wav")
    subprocess.run(
        [ffmpeg_bin, "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
         "-sample_fmt", "s16", str(out)],
        capture_output=True, check=True)
    return out


def wav_to_array(wav_path):
    """读取 16k 单声道 wav 为 float32 数组（不依赖 av，兼容性最好）"""
    import wave
    import numpy as np
    with wave.open(str(wav_path), "rb") as w:
        assert w.getsampwidth() == 2 and w.getnchannels() == 1
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return (data.astype(np.float32) / 32768.0)


def fmt_ms(ms):
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(segs, path):
    lines = [f"{i}\n{fmt_ms(st)} --> {fmt_ms(et)}\n{t.strip()}\n"
             for i, (t, st, et) in enumerate(segs, 1)]
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def write_txt(segs, path):
    Path(path).write_text(
        "\n".join(t.strip() for t, _, _ in segs if t.strip()) + "\n",
        encoding="utf-8")


def collect_inputs(inputs):
    files = []
    for p in inputs:
        pp = Path(p)
        if pp.is_dir():
            # 递归扫描所有子文件夹
            files += sorted(x for x in pp.rglob("*")
                            if x.is_file() and x.suffix.lower() in AUDIO_EXT
                            and not x.name.startswith("~$"))
        elif pp.exists():
            files.append(pp)
    return files


def process_one(path, ffmpeg_bin, tmp_dir, progress=None):
    print(f"▶ 准备音频: {path.name}", flush=True)
    wav = to_mono16k(path, ffmpeg_bin, tmp_dir)
    print("▶ 本地识别中（不联网，长音频请耐心等待）...", flush=True)
    model = load_model()
    seg_iter, info = model.transcribe(wav_to_array(wav), language="zh",
                                      vad_filter=True,
                                      beam_size=BEAM_SIZE,
                                      condition_on_previous_text=False,
                                      vad_parameters={"min_silence_duration_ms": 500})
    total = max(getattr(info, "duration", 0) or 0, 0.1)
    segs = []
    for s in seg_iter:
        t = s.text.strip()
        if t:
            segs.append((t, int(s.start * 1000), int(s.end * 1000)))
        if progress:
            progress(min(0.99, s.end / total))
    if progress:
        progress(1.0)
    if not segs:
        raise RuntimeError("没有识别到任何语音内容")
    if OUT_FORMAT in ("srt", "both"):
        write_srt(segs, path.with_suffix(".srt"))
    if OUT_FORMAT in ("txt", "both"):
        write_txt(segs, path.with_suffix(".txt"))
    chars = sum(len(t) for t, _, _ in segs)
    made = "SRT" if OUT_FORMAT == "srt" else "TXT"
    print(f"✔ 完成: {path.with_suffix('.' + made.lower()).name}（{chars}字）", flush=True)


def _pool_work(args):
    """多进程工作函数：每个子进程独立加载模型。"""
    f, ffmpeg_bin = args
    tmp = Path("_tmp_asr_work")
    tmp.mkdir(exist_ok=True)
    try:
        process_one(Path(f), ffmpeg_bin, tmp)
        return (str(f), True, None)
    except Exception as e:  # noqa: BLE001
        return (str(f), False, str(e))


def main(argv):
    files = collect_inputs(argv)
    if not files:
        print("用法示例：")
        print("  python 语音转文字本地版.py 视频1.mp4 音频2.mp3   （可多个）")
        print("  python 语音转文字本地版.py D:\\视频文件夹        （整个文件夹，含子文件夹）")
        return 1
    ffmpeg_bin = find_ffmpeg()
    if not ffmpeg_bin:
        print("未找到 ffmpeg，请安装或把 ffmpeg.exe 放在本脚本同目录。")
        return 1
    # 按当前输出格式判断已完成（断点续跑）
    todo = [f for f in files if not outputs_exist(f)]
    skipped = len(files) - len(todo)
    print(f"共 {len(files)} 个文件：已完成跳过 {skipped} 个，待处理 {len(todo)} 个"
          f"（模型 {MODEL_SIZE}，束宽 {BEAM_SIZE}，本地离线）", flush=True)
    if not todo:
        print("全部已完成，无需处理。")
        return 0
    ok = fail = 0
    failed = []
    workers = max(1, int(os.environ.get("ASR_WORKERS", "1")))
    workers = min(workers, len(todo))
    if workers > 1:
        print(f"启用 {workers} 个并行进程加速（每进程独立加载模型）", flush=True)
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for i, (fs, okflag, err) in enumerate(
                    ex.map(_pool_work, [(f, ffmpeg_bin) for f in todo]), 1):
                name = Path(fs).name
                if okflag:
                    ok += 1
                    print(f"[{i}/{len(todo)}] ✔ {name}", flush=True)
                else:
                    fail += 1
                    failed.append(name)
                    print(f"[{i}/{len(todo)}] ✗ 失败: {name} —— {err}", flush=True)
    else:
        tmp_dir = Path("_tmp_asr_work")
        tmp_dir.mkdir(exist_ok=True)
        for i, f in enumerate(todo, 1):
            print(f"\n========== [{i}/{len(todo)}] {f.name} ==========", flush=True)
            try:
                process_one(f, ffmpeg_bin, tmp_dir)
                ok += 1
            except Exception as e:  # noqa: BLE001
                print(f"✗ 失败: {f.name} —— {e}", flush=True)
                fail += 1
                failed.append(f.name)
    print(f"\n===== 全部完成：成功 {ok} 个，失败 {fail} 个，跳过 {skipped} 个 =====", flush=True)
    if failed:
        for n in failed:
            print(f"  - {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
