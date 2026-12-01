#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
我的语音识别助手（零依赖单文件版）
- 参考 AsrTools / VideoCaptioner 的核心思路，直接调用免费识别接口，无需账号、无需密钥
- 支持视频(mp4/mkv/mov/avi/webm等)和音频(mp3/wav/m4a/flac/aac等)，视频自动提取声音
- 支持批量：命令行可拖入多个文件或整个文件夹
- 同时输出 同名.srt（真实时间轴字幕）和 同名.txt（纯文本）
- 识别失败自动换通道重试：必剪(B站)接口 → 快手接口
- 只用 Python 标准库，无需 pip 安装任何东西；仅处理非标准音频时需要 ffmpeg
"""

import json
import os
import subprocess
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path

AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".flac", ".aac"}
BCUT_SUPPORTED = {".flac", ".m4a", ".mp3", ".wav"}  # 必剪接口直接接受的格式
VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".ts", ".wmv"}
MEDIA_EXTS = AUDIO_EXTS | VIDEO_EXTS

HEADERS = {
    "User-Agent": "Bilibili/1.0.0 (https://www.bilibili.com)",
    "Content-Type": "application/json",
}
API_BASE = "https://member.bilibili.com/x/bcut/rubick-interface"


# ---------- 通用工具 ----------

def http_json(url, payload=None, headers=HEADERS, method=None, timeout=60):
    """发请求并解析 JSON（内置 2 次重试）"""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    last_err = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(1 + attempt)
    raise RuntimeError(f"网络请求失败: {url} ({last_err})")


def find_ffmpeg():
    """依次查找：脚本同目录 → 当前目录 → 系统 PATH"""
    names = ["ffmpeg.exe", "ffmpeg"] if os.name == "nt" else ["ffmpeg"]
    for d in {str(Path(__file__).resolve().parent), os.getcwd()}:
        for n in names:
            p = os.path.join(d, n)
            if os.path.isfile(p):
                return p
    for n in names:
        try:
            subprocess.run([n, "-version"], capture_output=True, timeout=10)
            return n
        except Exception:
            continue
    return None


def to_mp3(input_path, ffmpeg_bin, tmp_dir):
    """把任意音视频转成 16k 单声道 mp3；若本身就是必剪支持的格式则原样返回"""
    src = Path(input_path)
    if src.suffix.lower() in BCUT_SUPPORTED:
        return src
    if not ffmpeg_bin:
        raise RuntimeError(
            f"文件 {src.name} 需要用 ffmpeg 转换后才能识别。\n"
            f"解决办法：把你电脑上已有的 AsrTools 文件夹里的 ffmpeg.exe 复制到本脚本同一文件夹，再重试。"
        )
    out = Path(tmp_dir) / (src.stem + "_conv.mp3")
    cmd = [ffmpeg_bin, "-y", "-v", "error", "-i", str(src),
           "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not out.exists():
        raise RuntimeError(f"ffmpeg 转换失败: {r.stderr.strip()[:300]}")
    return out


def fmt_ms(ms):
    ms = max(0, int(ms))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms2 = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms2:03d}"


# ---------- 通道一：必剪(B站)接口 ----------

def asr_bcut(mp3_path):
    audio = Path(mp3_path).read_bytes()
    # 1. 申请上传
    resp = http_json(API_BASE + "/resource/create", {
        "type": 2, "name": "audio.mp3", "size": len(audio),
        "ResourceFileType": "mp3", "model_id": "8",
    })
    d = resp["data"]
    etags = []
    # 2. 分片上传
    for i, url in enumerate(d["upload_urls"]):
        start = i * d["per_size"]
        part = audio[start:start + d["per_size"]]
        req = urllib.request.Request(url, data=part, headers=HEADERS, method="PUT")
        with urllib.request.urlopen(req, timeout=120) as r:
            etags.append(r.headers.get("Etag", ""))
    # 3. 提交上传
    resp = http_json(API_BASE + "/resource/create/complete", {
        "InBossKey": d["in_boss_key"], "ResourceId": d["resource_id"],
        "Etags": ",".join(etags), "UploadId": d["upload_id"], "model_id": "8",
    })
    download_url = resp["data"]["download_url"]
    # 4. 创建任务
    resp = http_json(API_BASE + "/task", {"resource": download_url, "model_id": "8"})
    task_id = resp["data"]["task_id"]
    # 5. 轮询结果
    for _ in range(300):
        resp = http_json(API_BASE + "/task/result",
                         payload=None, method="GET") if False else None
        req = urllib.request.Request(
            API_BASE + "/task/result?model_id=7&task_id=" + task_id, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=60) as r:
            result = json.loads(r.read().decode("utf-8"))["data"]
        if result.get("state") == 4:
            break
        time.sleep(1)
    else:
        raise RuntimeError("必剪接口任务超时")
    return [(u["transcript"], u["start_time"], u["end_time"])
            for u in json.loads(result["result"])["utterances"]]


# ---------- 通道二：快手接口（自动备用） ----------

def asr_kuaishou(mp3_path):
    boundary = "----MyTranscriberBoundary7d1a2c"
    audio = Path(mp3_path).read_bytes()
    body = b""
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"typeId\"\r\n\r\n1\r\n"
             ).encode("utf-8")
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
             f"filename=\"audio.mp3\"\r\nContent-Type: audio/mpeg\r\n\r\n").encode("utf-8")
    body += audio + b"\r\n"
    body += f"--{boundary}--\r\n".encode("utf-8")
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
    }
    req = urllib.request.Request(
        "https://ai.kuaishou.com/api/effects/subtitle_generate",
        data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=300) as r:
        result = json.loads(r.read().decode("utf-8"))
    data = result.get("data")
    if not data or not data.get("text"):
        raise RuntimeError(f"接口未返回结果（可能被限流）: {str(result)[:120]}")
    return [(u["text"], u["start_time"], u["end_time"])
            for u in data["text"]]


CHANNELS = [("必剪(B站)", asr_bcut), ("快手", asr_kuaishou)]


def recognize(mp3_path):
    """依次尝试各通道；每个通道内做递增等待重试（应对免费接口限流）"""
    waits = (5, 15, 30)
    last_err = None
    for name, fn in CHANNELS:
        for attempt in range(3):
            try:
                if attempt:
                    wait = waits[attempt - 1]
                    print(f"    等待 {wait} 秒后用 [{name}] 通道第 {attempt+1} 次重试...")
                    time.sleep(wait)
                print(f"    使用 [{name}] 通道识别（第 {attempt+1} 次）...")
                segs = fn(mp3_path)
                if segs:
                    return segs
                raise RuntimeError("返回空结果")
            except Exception as e:  # noqa: BLE001
                last_err = e
                print(f"    ✗ [{name}] 通道第 {attempt+1} 次尝试失败（{e}）")
        print(f"    [{name}] 通道连续 3 次失败，切换备用通道...")
    raise RuntimeError(f"所有通道均失败: {last_err}")


# ---------- 输出 ----------

def write_srt(segs, path):
    lines = []
    for i, (text, st, et) in enumerate(segs, 1):
        lines.append(f"{i}\n{fmt_ms(st)} --> {fmt_ms(et)}\n{text.strip()}\n")
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def write_txt(segs, path):
    """与 SRT 一一对应：每条字幕独立一行，阅读体验与字幕相同"""
    lines = [t.strip() for t, _, _ in segs if t.strip()]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------- 批量主流程 ----------

def collect_inputs(targets):
    files = []
    for t in targets:
        p = Path(t)
        if p.is_dir():
            for sub in sorted(p.rglob("*")):
                if sub.is_file() and sub.suffix.lower() in MEDIA_EXTS \
                        and not any(part.startswith(".") for part in sub.parts):
                    files.append(sub)
        elif p.is_file() and p.suffix.lower() in MEDIA_EXTS:
            files.append(p)
        else:
            print(f"✗ 跳过（不是支持的音视频文件）: {t}")
    return files


def process_one(f, ffmpeg_bin, tmp_dir):
    print(f"▶ 准备音频: {f.name}")
    mp3 = to_mp3(f, ffmpeg_bin, tmp_dir)
    try:
        print(f"▶ 正在识别（长音频请耐心等待）...")
        segs = recognize(mp3)
    finally:
        if mp3 != Path(f):
            try:
                mp3.unlink()
            except OSError:
                pass
    out_srt = f.with_suffix(".srt")
    out_txt = f.with_suffix(".txt")
    write_srt(segs, out_srt)
    write_txt(segs, out_txt)
    total = sum(len(t) for t, _, _ in segs)
    print(f"✔ 完成: {out_srt.name}（{len(segs)}条字幕）+ {out_txt.name}（{total}字）")


def main():
    targets = sys.argv[1:]
    if not targets:
        print("=" * 50)
        print("  我的语音识别助手")
        print("  请把音视频文件或文件夹拖到本窗口，然后按回车")
        print("=" * 50)
        targets = input("拖到这里> ").strip().strip('"').split('" "')
        targets = [t.strip('"') for t in targets if t.strip()]
    files = collect_inputs(targets)
    if not files:
        print("没有找到可识别的音视频文件。支持 mp4/mkv/mov/mp3/wav/m4a/flac 等格式。")
        return 1
    print(f"共找到 {len(files)} 个文件，开始处理：")
    for i, f in enumerate(files, 1):
        print(f"  {i}. {f}")
    ffmpeg_bin = find_ffmpeg()
    if ffmpeg_bin:
        print(f"ffmpeg: {ffmpeg_bin}")
    tmp_dir = Path("_tmp_asr_work")
    tmp_dir.mkdir(exist_ok=True)
    ok = fail = 0
    failed_names = []
    for i, f in enumerate(files, 1):
        print(f"\n========== [{i}/{len(files)}] {f.name} ==========")
        try:
            process_one(f, ffmpeg_bin, tmp_dir)
            ok += 1
        except Exception as e:  # noqa: BLE001
            print(f"✗ 失败: {f.name} —— {e}")
            fail += 1
            failed_names.append(f.name)
        if i < len(files):
            print("（为避免接口限流，休息 8 秒后处理下一个文件...）")
            time.sleep(8)
    print(f"\n===== 全部完成：成功 {ok} 个，失败 {fail} 个 =====")
    if fail:
        print("失败的文件：")
        for n in failed_names:
            print(f"  - {n}")
        print("提示：免费接口有频率限制，等几分钟后再把上面列出的失败文件单独跑一次通常就能成功。")
    return 0 if not fail else 2


if __name__ == "__main__":
    sys.exit(main() or 0)
