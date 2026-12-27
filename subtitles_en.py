#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""English subtitles: balanced word wrapping and classical Chinese quotes above translations."""
from pathlib import Path

import build_episode as be

_FONTS = {}
MAXW = {"Default": 1000, "Quote": 1000}

def _w(text, style):
    key = style if style in ("Default", "Quote") else "Default"
    if key not in _FONTS:
        _FONTS[key] = be.pil_font(be.FONT_SERIF_BOLD, 66 if key == "Quote" else 62)
    f = _FONTS[key]
    return f.getlength(text) + len(text)  # ASS Spacing=1 adds ~1px per char

def _balance(words, style, maxw):
    """Split words into the fewest lines that fit, then balance line lengths."""
    text = " ".join(words)
    if _w(text, style) <= maxw:
        return [text]
    # Greedy pass determines the minimum number of lines.
    lines, cur = [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if cur and _w(t, style) > maxw:
            lines.append(cur)
            cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    need = len(lines)
    # balance: search split minimizing max width, for 'need' lines
    best = None
    def rec(start, left, acc):
        nonlocal best
        if left == 1:
            seg = " ".join(words[start:])
            if _w(seg, style) <= maxw:
                cand = acc + [seg]
                score = max(_w(x, style) for x in cand)
                # penalize a last line that is a single short word
                if len(cand[-1].split()) == 1 and len(cand[-1]) <= 6:
                    score += 300
                if best is None or score < best[0]:
                    best = (score, cand)
            return
        for end in range(start + 1, len(words) - left + 2):
            seg = " ".join(words[start:end])
            if _w(seg, style) > maxw:
                break
            rec(end, left - 1, acc + [seg])
    rec(0, need, [])
    return best[1] if best else lines

def wrap_en(text, style="Default"):
    maxw = MAXW.get(style, 940)
    out = []
    for part in text.split("\n"):
        out += _balance(part.split(), style, maxw)
    return "\\N".join(out)

def build_ass_en(sb, timeline, total, out):
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {be.W}
PlayResY: {be.H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Serif CJK SC,62,&H00FFFFFF,&H00FFFFFF,&H00202020,&H96000000,-1,0,0,0,100,100,1,0,1,4,2,2,70,70,560,1
Style: Quote,Noto Serif CJK SC,66,&H00B4E6F6,&H00B4E6F6,&H00202020,&H96000000,-1,0,0,0,100,100,1,0,1,4,2,2,70,70,560,1
Style: ZhQuote,Noto Serif CJK SC,60,&H00B4E6F6,&H00B4E6F6,&H00202020,&H96000000,-1,0,0,0,100,100,4,0,1,4,2,2,70,70,560,1
Style: Title,Noto Serif CJK SC,92,&H002A2A2A,&H00FFFFFF,&H60FFFFFF,&H00000000,-1,0,0,0,100,100,2,0,1,2,0,8,60,60,230,1
Style: Source,Noto Serif CJK SC,50,&H003A3A3A,&H00FFFFFF,&H60FFFFFF,&H00000000,0,0,0,0,100,100,3,0,1,1,0,8,60,60,580,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    tl = sb.get("title_lines", [])
    if tl:
        ev.append(f"Dialogue: 0,{be.ass_time(0)},{be.ass_time(total)},Title,,0,0,0,,{{\\fad(600,800)}}" + "\\N".join(tl))
    if sb.get("source"):
        ev.append(f"Dialogue: 0,{be.ass_time(0)},{be.ass_time(total)},Source,,0,0,0,,{{\\fad(600,800)}}—— {sb['source']}")
    zh_by_k = {}
    k = 0
    for sc in sb["scenes"]:
        for ln in sc["lines"]:
            if ln.get("zh"):
                zh_by_k[k] = ln["zh"]
            k += 1
    for i, e in enumerate(timeline):
        style = e["style"]
        txt = wrap_en(e["caption"], style).replace("{", "").replace("}", "")
        n_lines = txt.count("\\N") + 1
        st = e["start"] - 0.05
        en = e["sub_end"]
        # libass collision handling displaces subtitles when consecutive events overlap
        # (sub_end = next start - 0.04, while the next event starts at next start - 0.05),
        # which pushed the Chinese line below the English or the English block to the top.
        # End each event just before the next one starts so events never overlap.
        if i + 1 < len(timeline):
            en = min(en, timeline[i + 1]["start"] - 0.05 - 0.01)
        en = max(en, st + 0.2)
        ev.append(f"Dialogue: 0,{be.ass_time(st)},{be.ass_time(en)},{style},,0,0,0,,{{\\fad(120,100)}}{txt}")
        if e["k"] in zh_by_k:
            # place the classical Chinese line just above the English quote block
            fs = 66 if style == "Quote" else 62
            mv = 560 + int(n_lines * fs * 1.25) + 30
            ev.append(f"Dialogue: 0,{be.ass_time(st)},{be.ass_time(en)},ZhQuote,,0,0,{mv},,{{\\fad(120,100)}}{zh_by_k[e['k']]}")
    Path(out).write_text(header + "\n".join(ev) + "\n", encoding="utf-8")
    return out
