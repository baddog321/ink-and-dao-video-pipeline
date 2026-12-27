#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Bilingual vertical short-video renderer / 中英文竖屏短视频渲染器

Usage:
  python build_episode.py examples/ep20/storyboard.json
  python build_episode.py examples/ep20/en/storyboard.json --skip-tts

Input: a JSON storyboard with scenes, narration lines, and illustration paths.
Output (next to the storyboard): output.mp4, cover.jpg, copy.md, subs.ass,
build_report.json, and intermediate files in work/.
This script never uploads or publishes anything.
"""
import argparse, asyncio, json, math, os, re, shutil, subprocess, wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
W, H, FPS = 1080, 1920, 30
XF = 0.6  # 转场时长（秒）
def find_font(env_name, candidates):
    """Locate a CJK font; environment variables override the default search."""
    override = os.environ.get(env_name)
    if override:
        p = Path(override).expanduser()
        if not p.is_file():
            raise RuntimeError(f"{env_name} does not point to a font file")
        return str(p)
    for c in candidates:
        if Path(c).is_file():
            return c
    return candidates[0]


FONT_SERIF_BOLD = find_font("INKDAO_FONT_SERIF_BOLD", [
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSerifCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSerifCJK-Bold.ttc",
])
FONT_SERIF = find_font("INKDAO_FONT_SERIF", [
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSerifCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSerifCJK-Regular.ttc",
])
FONT_SANS = find_font("INKDAO_FONT_SANS", [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
])


def run(cmd, **kw):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError("命令失败: " + " ".join(map(str, cmd)) + "\n" + r.stderr[-3000:])
    return r


def probe_dur(p):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)])
    return float(r.stdout.strip())


# ---------------------------------------------------------------- 配音
async def tts_line(text, voice, rate, pitch, out):
    import edge_tts
    speak = re.sub(r"[“”\"《》]", "", text)
    for attempt in range(4):
        try:
            c = edge_tts.Communicate(speak, voice, rate=rate, pitch=pitch)
            await c.save(str(out))
            if out.exists() and out.stat().st_size > 1000:
                return
        except Exception as e:
            err = e
        await asyncio.sleep(2 + attempt * 2)
    raise RuntimeError(f"TTS 失败: {text}")


def make_voice(sb, ep_dir, skip_tts=False):
    work = ep_dir / "work"
    work.mkdir(exist_ok=True)
    voice = sb.get("voice", "zh-CN-YunyangNeural")
    rate = sb.get("rate", "-8%")
    pitch = sb.get("pitch", "-2Hz")
    lines = []
    for si, sc in enumerate(sb["scenes"]):
        for li, ln in enumerate(sc["lines"]):
            lines.append((si, li, ln))

    async def all_tts():
        for k, (si, li, ln) in enumerate(lines):
            mp3 = work / f"line_{k:02d}.mp3"
            if skip_tts and mp3.exists():
                continue
            await tts_line(ln["text"], voice, rate, pitch, mp3)
    asyncio.run(all_tts())

    # 统一转 48k 单声道 wav，去首尾静音
    sr = 48000
    gap_line = float(sb.get("gap_line", 0.28))
    gap_scene = float(sb.get("gap_scene", 0.55))
    lead = float(sb.get("lead_silence", 0.35))
    tail = float(sb.get("tail_silence", 1.2))
    pieces = [np.zeros(int(lead * sr), dtype=np.float32)]
    timeline = []
    t = lead
    prev_scene = None
    for k, (si, li, ln) in enumerate(lines):
        wav = work / f"line_{k:02d}.wav"
        run(["ffmpeg", "-y", "-v", "error", "-i", str(work / f"line_{k:02d}.mp3"),
             "-af", "silenceremove=start_periods=1:start_threshold=-50dB,areverse,silenceremove=start_periods=1:start_threshold=-50dB,areverse",
             "-ar", str(sr), "-ac", "1", "-c:a", "pcm_s16le", str(wav)])
        with wave.open(str(wav)) as wf:
            a = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        # 轻微淡入淡出避免咔哒声
        n = min(240, len(a) // 4)
        if n > 0:
            a[:n] *= np.linspace(0, 1, n); a[-n:] *= np.linspace(1, 0, n)
        if prev_scene is not None:
            g = gap_scene if si != prev_scene else gap_line
            pieces.append(np.zeros(int(g * sr), dtype=np.float32)); t += g
        start = t
        pieces.append(a); t += len(a) / sr
        timeline.append({"k": k, "scene": si, "text": ln["text"], "caption": ln.get("caption", ln["text"]),
                         "style": ln.get("style", "Default"), "start": start, "end": t})
        prev_scene = si
    pieces.append(np.zeros(int(tail * sr), dtype=np.float32)); t += tail
    audio = np.concatenate(pieces)
    vwav = work / "voice.wav"
    with wave.open(str(vwav), "w") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    # 字幕结束时间延到下一句开始前
    for i, e in enumerate(timeline):
        nxt = timeline[i + 1]["start"] if i + 1 < len(timeline) else e["end"] + 0.8
        e["sub_end"] = min(nxt - 0.04, e["end"] + 0.45)
    (work / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8")
    return vwav, timeline, t


# ---------------------------------------------------------------- 背景音（五声音阶）
def make_bgm(dur, out, sr=48000, seed=8):
    rng = np.random.default_rng(seed)
    n = int(dur * sr)
    t = np.arange(n) / sr
    mix = np.zeros(n)
    # 宫调五声：D宫 (D E F# A B)，低音持续音
    base = {"D2": 73.42, "A2": 110.0, "D3": 146.83, "E3": 164.81, "F#3": 185.0,
            "A3": 220.0, "B3": 246.94, "D4": 293.66, "E4": 329.63, "F#4": 369.99, "A4": 440.0}
    # 铺底 pad
    for name, amp in [("D2", 0.35), ("A2", 0.22), ("D3", 0.16), ("F#3", 0.08)]:
        f = base[name]
        lfo = 1 + 0.15 * np.sin(2 * np.pi * 0.07 * t + rng.uniform(0, 6))
        mix += amp * lfo * (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(2 * np.pi * 2 * f * t))
    # 缓慢的“古琴/古筝”式拨弦：每 1.6~2.6 秒一个音
    notes = ["D3", "E3", "F#3", "A3", "B3", "D4", "E4", "F#4", "A4"]
    pos = 0.8
    idx = 2
    while pos < dur - 1.0:
        idx = int(np.clip(idx + rng.integers(-2, 3), 0, len(notes) - 1))
        f = base[notes[idx]]
        start = int(pos * sr)
        ln = min(n - start, int(4.5 * sr))
        tt = np.arange(ln) / sr
        env = np.exp(-tt * 1.1) * np.minimum(1, tt / 0.01)
        tone = (np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(2 * np.pi * 2 * f * tt) * np.exp(-tt * 2)
                + 0.12 * np.sin(2 * np.pi * 3 * f * tt) * np.exp(-tt * 3))
        mix[start:start + ln] += 0.32 * env * tone
        pos += rng.uniform(1.6, 2.6)
    # 简单混响（多抽头延迟）
    wet = mix.copy()
    for d, g in [(0.089, 0.35), (0.173, 0.28), (0.293, 0.2), (0.431, 0.14), (0.617, 0.09)]:
        ds = int(d * sr)
        wet[ds:] += g * mix[:-ds]
    mix = wet
    # 首尾淡入淡出
    fi, fo = int(2.5 * sr), int(3.0 * sr)
    mix[:fi] *= np.linspace(0, 1, fi)
    mix[-fo:] *= np.linspace(1, 0, fo)
    mix /= np.max(np.abs(mix)) + 1e-9
    st = np.stack([mix, np.roll(mix, 300)], axis=1) * 0.8
    with wave.open(str(out), "w") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes((st * 32767).astype(np.int16).tobytes())
    return out


# ---------------------------------------------------------------- 真实背景音乐（assets/bgm/）
BGM_DIR = ROOT / "assets" / "bgm"
BGM_EXTS = {".mp3", ".wav", ".ogg", ".oga", ".opus", ".m4a", ".flac"}
DEFAULT_BGM_GAIN_DB = -15.0   # relative to music normalized to -16 LUFS
BGM_FADE_IN, BGM_FADE_OUT = 1.8, 2.8
# 温和压缩：古琴音符之间的衰减和空隙被抬起，避免句间停顿处背景音乐“消失”
BGM_COMPRESS = "acompressor=threshold=-32dB:ratio=4:attack=50:release=600:makeup=2"


def bgm_gain_db(sb):
    """Background music gain in dB; defaults to -15."""
    return float(sb.get("bgm_gain_db", DEFAULT_BGM_GAIN_DB))


def list_bgm_files():
    if not BGM_DIR.is_dir():
        return []
    return sorted(p for p in BGM_DIR.iterdir()
                  if p.is_file() and p.suffix.lower() in BGM_EXTS and p.stat().st_size > 10000)


def choose_bgm_source(sb, ep_dir):
    """返回要使用的背景音乐文件；返回 None 表示回退到 make_bgm() 合成音。
    优先级：storyboard["bgm"] 指定路径（"synth" = 强制合成音）> assets/bgm/ 中按期号确定性挑选。"""
    spec = sb.get("bgm")
    if spec:
        if str(spec).strip().lower() in ("synth", "generated", "none"):
            return None
        p = Path(str(spec))
        cands = [p] if p.is_absolute() else [ep_dir / p, BGM_DIR / p, ROOT / p]
        for c in cands:
            if c.is_file():
                return c
        print(f"      警告：storyboard 指定的 bgm 不存在：{spec}，改为自动挑选")
    files = list_bgm_files()
    if not files:
        return None
    import hashlib
    name = ep_dir.parent.name if ep_dir.name == "en" else ep_dir.name
    m = re.search(r"(\d+)", name)
    if m:  # ep01/ep02/... 按期号轮换，保证相邻两期不同曲
        idx = (int(m.group(1)) - 1) % len(files)
    else:
        idx = int(hashlib.md5(name.encode("utf-8")).hexdigest(), 16) % len(files)
    return files[idx]


def _loudnorm_measure(path):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
                        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


def prepare_bgm(sb, ep_dir, dur, out):
    """准备与视频等长的背景音乐：真实曲目 → 循环补足 → 截取 → 两遍 loudnorm 归一到 -16 LUFS → 淡入淡出。
    没有可用曲目或解码失败时回退到 make_bgm() 合成音。返回 (wav路径, 来源描述)。"""
    src = choose_bgm_source(sb, ep_dir)
    if src is None:
        make_bgm(dur, out)
        return out, "合成五声音阶背景音（make_bgm）"
    work = Path(out).parent
    try:
        raw = work / "bgm_src.wav"
        # 循环（不够长时）并截取到视频时长；去直流/低频隆隆声（老录音常带直流偏移）
        run(["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", str(src), "-t", f"{dur:.3f}",
             "-af", "highpass=f=40,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo",
             "-c:a", "pcm_f32le", str(raw)])
        if probe_dur(raw) < dur - 0.5:
            raise RuntimeError("背景音乐解码后时长不足")
        if sb.get("bgm_compress", True):
            comp = work / "bgm_comp.wav"
            run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af", BGM_COMPRESS, "-c:a", "pcm_f32le", str(comp)])
            comp.replace(raw)
        meas = _loudnorm_measure(raw)
        ln = "loudnorm=I=-16:TP=-1.5:LRA=11"
        if meas and all(k in meas for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")) \
                and float(meas["input_i"]) > -70:
            ln += (f":measured_I={meas['input_i']}:measured_TP={meas['input_tp']}:measured_LRA={meas['input_lra']}"
                   f":measured_thresh={meas['input_thresh']}:offset={meas['target_offset']}:linear=true")
        fo_st = max(0.0, dur - BGM_FADE_OUT)
        af = (f"{ln},aresample=48000,afade=t=in:st=0:d={BGM_FADE_IN},"
              f"afade=t=out:st={fo_st:.3f}:d={BGM_FADE_OUT},apad=whole_dur={dur:.3f},atrim=0:{dur:.3f}")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af", af,
             "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out)])
        raw.unlink(missing_ok=True)
        return out, f"真实背景音乐 {src.name}"
    except Exception as e:
        print(f"      警告：处理背景音乐 {src} 失败，回退到合成音：{e}")
        make_bgm(dur, out)
        return out, "合成五声音阶背景音（make_bgm，真实曲目处理失败后回退）"


# ---------------------------------------------------------------- 字幕
def ass_time(s):
    cs = int(round(s * 100))
    h, cs = divmod(cs, 360000); m, cs = divmod(cs, 6000); sec, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{sec:02d}.{cs:02d}"


BREAK_AFTER = "，。？！；：、,.?!"


def wrap_cn(text, max_chars):
    text = text.strip()
    if len(text) <= max_chars:
        return text
    # 先按标点切成短语，再把短语拼成行，尽量不在词中间断开
    clauses, cur = [], ""
    for ch in text:
        cur += ch
        if ch in BREAK_AFTER:
            clauses.append(cur); cur = ""
    if cur:
        clauses.append(cur)
    # 过长的短语再均分
    parts = []
    for c in clauses:
        if len(c) <= max_chars + 2:
            parts.append(c)
        else:
            k = math.ceil(len(c) / max_chars)
            step = math.ceil(len(c) / k)
            parts += [c[i:i + step] for i in range(0, len(c), step)]
    n_lines = math.ceil(len(text) / max_chars)
    target = math.ceil(len(text) / n_lines)
    lines, cur = [], ""
    for i, pt in enumerate(parts):
        if cur and (len(cur) + len(pt) > max_chars + 1 or (len(cur) >= target and len(lines) < n_lines - 1 and len(cur) + len(pt) > target + 2)):
            lines.append(cur); cur = ""
        cur += pt
    if cur:
        lines.append(cur)
    # 行首标点移到上一行；去掉行尾多余空白
    fixed = []
    for l in lines:
        while fixed and l and l[0] in BREAK_AFTER + "”’）":
            fixed[-1] += l[0]; l = l[1:]
        if l:
            fixed.append(l)
    return "\\N".join(fixed)


def build_ass(sb, timeline, total, out):
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Serif CJK SC,70,&H00FFFFFF,&H00FFFFFF,&H00202020,&H96000000,-1,0,0,0,100,100,3,0,1,4,2,2,90,90,560,1
Style: Quote,Noto Serif CJK SC,80,&H00B4E6F6,&H00B4E6F6,&H00202020,&H96000000,-1,0,0,0,100,100,4,0,1,4,2,2,80,80,560,1
Style: Title,Noto Serif CJK SC,96,&H002A2A2A,&H00FFFFFF,&H60FFFFFF,&H00000000,-1,0,0,0,100,100,8,0,1,2,0,8,60,60,250,1
Style: Source,Noto Serif CJK SC,50,&H003A3A3A,&H00FFFFFF,&H60FFFFFF,&H00000000,0,0,0,0,100,100,6,0,1,1,0,8,60,60,500,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    tl = sb.get("title_lines", [])
    if tl:
        ev.append(f"Dialogue: 0,{ass_time(0)},{ass_time(total)},Title,,0,0,0,,{{\\fad(600,800)}}" + "\\N".join(tl))
    if sb.get("source"):
        ev.append(f"Dialogue: 0,{ass_time(0)},{ass_time(total)},Source,,0,0,0,,{{\\fad(600,800)}}—— {sb['source']}")
    for i, e in enumerate(timeline):
        style = e["style"]
        maxc = 11 if style == "Quote" else 13
        txt = wrap_cn(e["caption"], maxc).replace("{", "").replace("}", "")
        # Avoid libass collision handling moving overlapping subtitle events.
        st, en = e["start"] - 0.05, e["sub_end"]
        if i + 1 < len(timeline):
            en = min(en, timeline[i + 1]["start"] - 0.06)
        en = max(en, st + 0.2)
        ev.append(f"Dialogue: 0,{ass_time(st)},{ass_time(en)},{style},,0,0,0,,{{\\fad(120,100)}}{txt}")
    Path(out).write_text(header + "\n".join(ev) + "\n", encoding="utf-8")
    return out


# ---------------------------------------------------------------- 画面
def ken_burns(img, dur, motion, out):
    frames = max(2, int(round(dur * FPS)))
    # 先放大到 2 倍，减少 zoompan 抖动
    sw, sh = 2160, 3840
    p = f"(on/{frames - 1})"
    z_in = f"1.0+0.10*{p}"
    z_out = f"1.10-0.10*{p}"
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if motion == "zoom_in":
        z, x, y = z_in, cx, cy
    elif motion == "zoom_out":
        z, x, y = z_out, cx, cy
    elif motion == "pan_right":
        z, x, y = "1.08", f"(iw-iw/zoom)*{p}", cy
    elif motion == "pan_left":
        z, x, y = "1.08", f"(iw-iw/zoom)*(1-{p})", cy
    elif motion == "pan_down":
        z, x, y = "1.08", cx, f"(ih-ih/zoom)*{p}"
    elif motion == "pan_up":
        z, x, y = "1.08", cx, f"(ih-ih/zoom)*(1-{p})"
    else:
        z, x, y = z_in, cx, cy
    vf = (f"scale={sw}:{sh}:force_original_aspect_ratio=increase:flags=lanczos,crop={sw}:{sh},"
          f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps={FPS},format=yuv420p")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(img), "-vf", vf, "-frames:v", str(frames),
         "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-r", str(FPS), str(out)])
    return frames / FPS


def build_video(sb, ep_dir, timeline, voice, total, ass, bgm, out):
    work = ep_dir / "work"
    scenes = sb["scenes"]
    ns = len(scenes)
    # 场景切换点：下一场景第一句开始前 gap 的中点
    starts = [0.0]
    for si in range(1, ns):
        first = next(e for e in timeline if e["scene"] == si)
        prev = [e for e in timeline if e["scene"] == si - 1][-1]
        starts.append((prev["end"] + first["start"]) / 2)
    ends = starts[1:] + [total]
    clips, lens = [], []
    for si, sc in enumerate(scenes):
        # xfade 会吃掉重叠：每段长度 = 可见时长 + 与前一段重叠 + 与后一段重叠
        seg = (ends[si] - starts[si]) + (XF if si > 0 else 0) + (XF if si < ns - 1 else 0)
        clip = work / f"scene_{si}.mp4"
        ken_burns(ep_dir / sc["image"], seg + 0.1, sc.get("motion", "zoom_in"), clip)
        clips.append(clip); lens.append(probe_dur(clip))
    inputs = []
    for c in clips:
        inputs += ["-i", str(c)]
    fc = []
    prev = "[0:v]"
    acc = lens[0]
    for i in range(1, ns):
        off = acc - XF
        fc.append(f"{prev}[{i}:v]xfade=transition=fade:duration={XF}:offset={off:.3f}[x{i}]")
        acc = off + lens[i]
        prev = f"[x{i}]"
    # 顶部柔和提亮，保证标题可读；底部轻微压暗，保证字幕可读
    top_a = np.zeros(H, dtype=np.uint8)
    bot_a = np.zeros(H, dtype=np.uint8)
    for yy in range(H):
        if yy < 660:
            top_a[yy] = int(150 * (1 - yy / 660) ** 1.3)
        if yy > 1150:
            bot_a[yy] = int(120 * min(1.0, (yy - 1150) / 450))
    top = Image.new("RGBA", (W, H), (255, 252, 245, 0))
    bot = Image.new("RGBA", (W, H), (10, 12, 18, 0))
    top.putalpha(Image.fromarray(np.tile(top_a[:, None], (1, W))))
    bot.putalpha(Image.fromarray(np.tile(bot_a[:, None], (1, W))))
    Image.alpha_composite(top, bot).save(work / "overlay.png")
    inputs += ["-loop", "1", "-i", str(work / "overlay.png")]
    oi = ns
    fc.append(f"[{oi}:v]format=rgba[ov]")
    fc.append(f"{prev}[ov]overlay=0:0:shortest=1[ovd]")
    ass_esc = str(ass).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    fc.append(f"[ovd]ass='{ass_esc}',fade=t=in:st=0:d=0.6,fade=t=out:st={total - 0.8:.3f}:d=0.8,format=yuv420p[vout]")
    # 音频
    inputs += ["-i", str(voice), "-i", str(bgm)]
    vi, bi = ns + 1, ns + 2
    bg_gain = bgm_gain_db(sb)
    fc.append(f"[{vi}:a]aresample=48000,highpass=f=80,acompressor=threshold=-18dB:ratio=2.5:attack=10:release=150,volume=1.0,aformat=channel_layouts=stereo[vo]")
    fc.append(f"[vo]asplit[vo1][vo2]")
    # 背景音乐已在 prepare_bgm() 中归一到 -16 LUFS；这里只做增益和轻柔的人声闪避（说话时约压低 3~5 dB）
    fc.append(f"[{bi}:a]aresample=48000,lowpass=f=9000,volume={bg_gain}dB,aformat=channel_layouts=stereo[bg0]")
    fc.append(f"[bg0][vo2]sidechaincompress=threshold=0.05:ratio=2.2:attack=25:release=450[bg]")
    fc.append(f"[vo1][bg]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,afade=t=out:st={total - 1.0:.3f}:d=1.0[aout]")
    cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(fc),
           "-map", "[vout]", "-map", "[aout]", "-t", f"{total:.3f}",
           "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(out)]
    run(cmd)


# ---------------------------------------------------------------- 封面
def pil_font(path, size):
    # Noto CJK ttc: index 2 = SC? 由名称确认
    for idx in range(0, 6):
        try:
            f = ImageFont.truetype(path, size, index=idx)
            if "SC" in f.getname()[0] or "SC" in f.getname()[1]:
                return f
        except Exception:
            break
    return ImageFont.truetype(path, size)


def build_cover(sb, ep_dir, out):
    cv = sb.get("cover", {})
    img = Image.open(ep_dir / cv.get("image", sb["scenes"][0]["image"])).convert("RGB")
    # 等比放大裁切到 1080x1920
    s = max(W / img.width, H / img.height)
    img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    l = (img.width - W) // 2; t = (img.height - H) // 2
    img = img.crop((l, t, l + W, t + H)).convert("RGBA")
    # 顶部宣纸色渐变，便于放标题
    col = np.zeros(H, dtype=np.uint8)
    for yy in range(1050):
        col[yy] = int(215 * (1 - yy / 1050) ** 1.1)
    gd = Image.fromarray(np.tile(col[:, None], (1, W)))
    paper = Image.new("RGBA", (W, H), (246, 241, 230, 255)); paper.putalpha(gd)
    img = Image.alpha_composite(img, paper)
    d = ImageDraw.Draw(img)
    ink = (38, 36, 34, 255)
    y = 230
    if cv.get("kicker"):
        f = pil_font(FONT_SERIF, 58)
        txt = cv["kicker"]
        w = d.textlength(txt, font=f)
        d.text(((W - w) / 2, y), txt, font=f, fill=(90, 70, 50, 255))
        d.line([(W / 2 - w / 2 - 90, y + 40), (W / 2 - w / 2 - 25, y + 40)], fill=(150, 60, 45, 255), width=3)
        d.line([(W / 2 + w / 2 + 25, y + 40), (W / 2 + w / 2 + 90, y + 40)], fill=(150, 60, 45, 255), width=3)
        y += 130
    lines = cv.get("title_lines", sb.get("title_lines", []))
    size = 150
    f = pil_font(FONT_SERIF_BOLD, size)
    while max(d.textlength(x, font=f) for x in lines) > W - 140 and size > 80:
        size -= 6; f = pil_font(FONT_SERIF_BOLD, size)
    for i, line in enumerate(lines):
        w = d.textlength(line, font=f)
        color = (150, 48, 38, 255) if i == len(lines) - 1 and len(lines) > 1 else ink
        # 轻微描边增加清晰度
        d.text(((W - w) / 2, y), line, font=f, fill=color, stroke_width=2, stroke_fill=color)
        y += int(size * 1.32)
    if cv.get("subtitle"):
        y += 55
        f = pil_font(FONT_SERIF, 66)
        txt = cv["subtitle"]
        w = d.textlength(txt, font=f)
        pad = 40
        d.rounded_rectangle([(W - w) / 2 - pad, y - 12, (W + w) / 2 + pad, y + 96], radius=16, outline=(150, 60, 45, 255), width=3)
        d.text(((W - w) / 2, y), txt, font=f, fill=(70, 55, 45, 255))
    # Decorative cinnabar seal with two characters
    sx, sy, ss = W - 210, y + 150, 96
    d.rounded_rectangle([sx, sy, sx + ss, sy + ss], radius=8, fill=(168, 44, 36, 235))
    d.rounded_rectangle([sx + 10, sy + 10, sx + ss - 10, sy + ss - 10], radius=4, outline=(246, 236, 220, 230), width=3)
    sf = pil_font(FONT_SERIF_BOLD, 34)
    seal = cv.get("seal", "国学")
    bb = d.multiline_textbbox((0, 0), "\n".join(seal), font=sf, spacing=2, align="center")
    d.multiline_text((sx + ss / 2 - (bb[2] - bb[0]) / 2 - bb[0], sy + ss / 2 - (bb[3] - bb[1]) / 2 - bb[1]),
                     "\n".join(seal), font=sf, fill=(250, 242, 228, 255), spacing=2, align="center")
    img.convert("RGB").save(out, quality=93)


# ---------------------------------------------------------------- 文案
def build_copy(sb, out):
    from validate_copy import validate_copy

    c = sb.get("copy", {})
    english = sb.get("language") == "en"
    title = (" " if english else "").join(sb.get("title_lines", []))
    md = [f"# {sb['episode']} 发布文案：{title}", "", f"出处：{sb.get('source', '')}", "",
          "> 发布前请人工审核一遍；各平台如要求标注 AI 生成内容，请勾选对应声明。", ""]
    names = [("douyin", "抖音"), ("shipinhao", "微信视频号"), ("bilibili", "哔哩哔哩 B站"),
             ("xiaohongshu", "小红书"), ("kuaishou", "快手"), ("youtube", "YouTube")]
    for key, name in names:
        p = c.get(key)
        if not p:
            continue
        md += [f"## {name}", "", f"**标题：** {p['title']}", ""]
        if p.get("short_title"):
            md += [f"**短标题：** {p['short_title']}", ""]
        md += ["**正文：**", "", p["body"], ""]
        if p.get("tags"):
            md += ["**话题标签：** " + " ".join(p["tags"]), ""]
    p = c.get("youtube_tiktok")
    if p:
        md += ["## YouTube Shorts / TikTok", "", f"**标题（中文）：** {p['title_cn']}", "",
               f"**Title (English):** {p['title_en']}", "", "**简介（中文）：**", "", p["body_cn"], "",
               "**Description (English):**", "", p["body_en"], ""]
        if p.get("tags"):
            md += ["**Tags / 标签：** " + " ".join(p["tags"]) + " #shorts", ""]
    issues = validate_copy(c)
    if issues:
        md += ["## 发布前需修正 / Fix before publishing", ""]
        md += [f"- {issue}" for issue in issues] + [""]
    Path(out).write_text("\n".join(md), encoding="utf-8")


# ---------------------------------------------------------------- 校验
def check(out):
    r = run(["ffprobe", "-v", "error", "-show_entries",
             "stream=index,codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels:format=duration,size",
             "-of", "json", str(out)])
    info = json.loads(r.stdout)
    v = [s for s in info["streams"] if s["codec_type"] == "video"]
    a = [s for s in info["streams"] if s["codec_type"] == "audio"]
    # 响度
    lr = subprocess.run(["ffmpeg", "-v", "info", "-i", str(out), "-af", "ebur128=peak=true", "-f", "null", "-"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True).stderr
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", lr)
    pk = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", lr)
    rep = {"file": Path(out).name, "duration": float(info["format"]["duration"]), "size_bytes": int(info["format"]["size"]),
           "video": v[0] if v else None, "audio": a[0] if a else None,
           "integrated_lufs": float(m[-1]) if m else None, "peak_dbfs": float(pk[-1]) if pk else None}
    rep["ok"] = bool(v and a and v[0]["width"] == W and v[0]["height"] == H)
    return rep


def update_topics(sb, ep_dir, rep):
    tp = ROOT / "topics.json"
    if not tp.exists():
        return
    data = json.loads(tp.read_text(encoding="utf-8"))
    tid = sb.get("topic_id")
    for t in data.get("topics", []):
        if t.get("id") == tid:
            if t.get("status") != "published":
                t["status"] = "produced"
            t["episode"] = sb["episode"]
            output = (ep_dir / "output.mp4").resolve()
            try:
                t["output"] = output.relative_to(ROOT).as_posix()
            except ValueError:
                t["output"] = output.name
            t["duration"] = round(rep["duration"], 2)
    tp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def validate_storyboard(sb, ep_dir):
    """Fail early with a readable message if required inputs are missing."""
    for key in ("episode", "scenes"):
        if not sb.get(key):
            raise ValueError(f"Storyboard is missing '{key}'")
    if sb.get("language", "zh") not in ("zh", "en"):
        raise ValueError("language must be 'zh' or 'en'")
    for i, sc in enumerate(sb["scenes"], 1):
        if not sc.get("lines"):
            raise ValueError(f"Scene {i} has no narration lines")
        if not (ep_dir / sc["image"]).is_file():
            raise FileNotFoundError(f"Scene {i}: image not found: {sc['image']}")
    cover = sb.get("cover", {})
    cover_image = cover.get("image", sb["scenes"][0]["image"])
    if not (ep_dir / cover_image).is_file():
        raise FileNotFoundError(f"Cover image not found: {cover_image}")
    if not cover.get("title_lines", sb.get("title_lines")):
        raise ValueError("A title is required for the cover")


def render(sbp, skip_tts=False, no_topics_update=False, cover_only=False):
    sbp = Path(sbp).resolve()
    ep_dir = sbp.parent
    sb = json.loads(sbp.read_text(encoding="utf-8"))
    validate_storyboard(sb, ep_dir)
    for font in (FONT_SERIF_BOLD, FONT_SERIF):
        if not Path(font).is_file():
            raise RuntimeError("Noto CJK fonts not found. Install fonts-noto-cjk or set INKDAO_FONT_* variables.")
    if cover_only:
        build_cover(sb, ep_dir, ep_dir / "cover.jpg")
        build_copy(sb, ep_dir / "copy.md")
        print("Wrote cover.jpg and copy.md")
        return None
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise RuntimeError(f"{tool} is required; install FFmpeg with libass support.")
    english = sb.get("language", "zh") == "en"
    if english:
        sb.setdefault("voice", "en-US-AndrewNeural")
    print("[1/6] 生成配音 / narration…")
    voice, timeline, total = make_voice(sb, ep_dir, skip_tts)
    print(f"      总时长 {total:.2f}s，{len(timeline)} 句")
    print("[2/6] 合成背景音 / music…")
    bgm, bgm_src = prepare_bgm(sb, ep_dir, total, ep_dir / "work" / "bgm.wav")
    print(f"      使用：{bgm_src}，增益 {bgm_gain_db(sb)} dB")
    print("[3/6] 生成字幕 / subtitles…")
    if english:
        from subtitles_en import build_ass_en
        ass = build_ass_en(sb, timeline, total, ep_dir / "subs.ass")
    else:
        ass = build_ass(sb, timeline, total, ep_dir / "subs.ass")
    print("[4/6] 合成视频 / video…")
    out = ep_dir / "output.mp4"
    build_video(sb, ep_dir, timeline, voice, total, ass, bgm, out)
    print("[5/6] 生成封面与文案 / cover and copy…")
    build_cover(sb, ep_dir, ep_dir / "cover.jpg")
    build_copy(sb, ep_dir / "copy.md")
    print("[6/6] 校验 / verification…")
    report = check(out)
    (ep_dir / "build_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if not report["ok"]:
        raise RuntimeError("Output verification failed; see build_report.json")
    if not no_topics_update and not english:
        update_topics(sb, ep_dir, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def main():
    ap = argparse.ArgumentParser(description="Render a Chinese or English vertical short video from a JSON storyboard.")
    ap.add_argument("storyboard", help="Path to storyboard.json")
    ap.add_argument("--skip-tts", action="store_true", help="Reuse existing narration clips in work/")
    ap.add_argument("--no-topics-update", action="store_true", help="Do not change topics.json")
    ap.add_argument("--cover-only", action="store_true", help="Generate only the cover and publishing copy (offline)")
    a = ap.parse_args()
    render(a.storyboard, a.skip_tts, a.no_topics_update, a.cover_only)


if __name__ == "__main__":
    main()
