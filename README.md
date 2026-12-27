# Ink & Dao — Bilingual AI Short-Video Pipeline

**English** · [中文说明](#中文说明)

A human-in-the-loop pipeline that turns a JSON storyboard and a set of ink-wash illustrations into vertical short videos about Chinese philosophy. It powers two creator channels: **清心国学社** (Chinese) and **Ink & Dao** (English).

The pipeline renders 1080×1920 videos with narration, guqin music, burned-in subtitles, animated illustrations, a matching cover, and platform-specific publishing copy. An AI assistant helps prepare scripts, English adaptations, and illustrations outside this repository; the Python code here performs the repeatable media production.

<p align="center">
  <a href="https://youtube.com/shorts/xx8BJmzIQiY"><img src="docs/assets/cover-zh.jpg" alt="Episode 20 Chinese cover" width="260"></a>
  &nbsp;&nbsp;
  <a href="https://youtube.com/shorts/Ch-iwRmabpk"><img src="docs/assets/cover-en.jpg" alt="Episode 20 English cover" width="260"></a>
</p>

## Published work

| Edition | Channel | Episode 20: The Great Learning |
| --- | --- | --- |
| Chinese | [清心国学社](https://www.youtube.com/channel/UCQUd05LmQFbeI_a4jq8gGfw) | [Watch on YouTube Shorts](https://youtube.com/shorts/xx8BJmzIQiY) |
| English | [Ink & Dao](https://www.youtube.com/@InkAndDao) | [Watch on YouTube Shorts](https://youtube.com/shorts/Ch-iwRmabpk) |

The [included example](examples/ep20/storyboard.json) uses the storyboards and five illustrations from this published episode. The original production workflow has produced 20 Chinese episodes; the English edition was added as a separate adaptation.

## Architecture

```mermaid
flowchart LR
    A[Topic queue] --> B[AI-assisted script and storyboard]
    B --> C[Ink-wash illustrations]
    B --> D[English adaptation]
    C --> E[Chinese renderer]
    B --> E
    C --> F[English renderer]
    D --> F
    E --> G[Video, cover, subtitles, copy]
    F --> G
    G --> H[Technical checks and human review]
    H --> I[Publish after creator approval]
```

1. **Select a topic.** [next_topic.py](next_topic.py) reads [topics.json](topics.json) and returns the first pending topic, helping avoid repeats.
2. **Prepare the storyboard.** Check the classical source, then write a short script: opening hook, original quotation, plain-language explanation, and a question for viewers. Prepare text-free 9:16 illustrations. See [the editorial template](docs/EDITORIAL.md).
3. **Render.** The renderer synthesizes narration line by line and derives scene and subtitle timing from the actual audio.
4. **Review and publish.** Inspect the video, cover, and copy. The code never uploads anything; publishing happens only after the creator approves.

## Features

- **Narration-driven timeline.** Line-by-line text-to-speech with [edge-tts](https://github.com/rany2/edge-tts), retries, silence trimming, and configurable pauses. Use `--skip-tts` to reuse existing narration when changing visuals.
- **Guqin soundtrack.** Rotates between recorded guqin tracks, loops or trims them to length, normalizes loudness in two passes, and ducks the music under speech. Falls back to a synthesized pentatonic soundtrack if no recording is available.
- **Animated ink-wash scenes.** Six Ken Burns motions: zoom in/out and pan left/right/up/down, joined by 0.6-second crossfades.
- **Readable typography.** Burned-in ASS subtitles, highlighted classical quotations, and gradient overlays that keep titles and captions legible.
- **Automatic covers.** Pillow generates a 1080×1920 cover with auto-sized titles and a decorative cinnabar seal.
- **Publishing preparation.** Exports copy for Douyin, WeChat Channels, Bilibili, Xiaohongshu, Kuaishou, and YouTube, and checks the project's title and hashtag rules.
- **Technical verification.** Writes a JSON report with FFprobe stream information, duration, integrated loudness, and peak level.

## Bilingual production

Each language has its own storyboard and narration. Both editions share the same illustrations.

| | Chinese — 清心国学社 | English — Ink & Dao |
| --- | --- | --- |
| Storyboard | [examples/ep20/storyboard.json](examples/ep20/storyboard.json) | [examples/ep20/en/storyboard.json](examples/ep20/en/storyboard.json) |
| Language field | "zh" | "en" |
| Voice in the example | zh-CN-YunyangNeural | en-US-AndrewNeural |
| Subtitles | Wrapped at Chinese punctuation and character limits | Wrapped between words and balanced by rendered width |
| Classical quotations | Larger pale-gold text | Original Chinese displayed above the English translation |
| Published episode 20 | 59.0 seconds | 53.0 seconds |

The English storyboard is an adaptation prepared before rendering; this repository does not call a translation API. Add a zh field to any English line to show the original Chinese above it:

```json
{
  "text": "Know where to abide, and steadiness follows.",
  "style": "Quote",
  "zh": "知止而后有定"
}
```

## Quick start

### Requirements

- Python 3.10 or newer
- FFmpeg and FFprobe, with libx264 and libass support
- Noto CJK fonts

On Debian or Ubuntu:

```bash
sudo apt-get update
sudo apt-get install -y ffmpeg fonts-noto-cjk
```

On macOS, install FFmpeg with libass support (for example, a Homebrew build that includes it) and set the font overrides described below.

### Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Try it offline

Generate both covers and publishing-copy files without calling a speech service:

```bash
python build_bilingual.py examples/ep20 --cover-only
python validate_copy.py examples/ep20/storyboard.json examples/ep20/en/storyboard.json
```

### Render videos

```bash
# Chinese edition
python build_episode.py examples/ep20/storyboard.json --no-topics-update

# English edition
python build_episode.py examples/ep20/en/storyboard.json

# Both editions
python build_bilingual.py examples/ep20 --no-topics-update

# Reuse narration after editing visuals or subtitles
python build_episode.py examples/ep20/storyboard.json --skip-tts --no-topics-update
```

Narration requires an internet connection to the edge-tts service. No API key is required by this code. If you change narration text or the number of lines, rerun without `--skip-tts`.

Full-resolution rendering can take several minutes per video. Outputs are written next to each storyboard:

| File | Description |
| --- | --- |
| output.mp4 | 1080×1920, 30 fps, H.264 video and AAC audio |
| cover.jpg | 1080×1920 cover |
| copy.md | Publishing copy for review |
| subs.ass | Subtitle file |
| `build_report.json` | Technical verification report |
| work/ | Intermediate narration, music, timeline, and scene clips |

### Create your own episode

```bash
python next_topic.py
mkdir -p episodes
cp -r examples/ep20 episodes/ep01
```

Edit `episodes/ep01/storyboard.json` and `episodes/ep01/en/storyboard.json`, replace the images, and render. Image paths are relative to the storyboard that references them.

| Storyboard field | Purpose |
| --- | --- |
| language | zh (default) or en |
| scenes[].image, scenes[].motion | Illustration and camera motion: `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `pan_up`, `pan_down` |
| scenes[].lines[] | text for narration; optional caption, style (Default or Quote), and zh for English editions |
| voice, rate, pitch | edge-tts voice and delivery settings |
| gap_line, gap_scene, lead_silence, tail_silence | Pause durations in seconds |
| bgm | Music filename in `assets/bgm/`, a path, or synth |
| bgm_gain_db | Music gain; default -15 dB |
| cover | Cover image, kicker, title lines, subtitle, and seal |
| copy | Platform-specific publishing text |

Font overrides: `INKDAO_FONT_SERIF_BOLD`, `INKDAO_FONT_SERIF`, and `INKDAO_FONT_SANS`. Subtitles are rendered by libass using the font family **Noto Serif CJK SC**, so that family should also be installed for subtitle rendering.

### Tests

```bash
python -m unittest discover -s tests -v
```

### Preview the project website

```bash
python -m http.server 8000 --directory docs
```

Open http://localhost:8000. The `docs/` directory is a static site that can be served directly by GitHub Pages.

## Publishing rules

[validate_copy.py](validate_copy.py) checks the creator's publishing rules as of December 27, 2026. These are project rules, not a complete or permanent description of each platform's policies.

| Platform | Check |
| --- | --- |
| Douyin | Title up to 30 characters; up to 5 hashtags; additional topics as plain text |
| Xiaohongshu | Title up to 20 characters; topics separated by spaces |
| WeChat Channels | Short title up to 16 characters; no Chinese comma ， |
| Kuaishou | Up to 4 hashtags |

The example's publishing copy was adjusted to these rules. The videos linked above are the originally published renders.

## Repository structure

```text
.
├── build_episode.py        # Main renderer for Chinese and English
├── build_bilingual.py      # Render both editions of an episode
├── subtitles_en.py         # English and bilingual subtitle layout
├── next_topic.py           # Topic queue reader
├── validate_copy.py        # Publishing-copy checks
├── topics.json             # Example topic queue
├── assets/bgm/             # Licensed guqin recordings and credits
├── examples/ep20/          # Published episode 20 storyboards and illustrations
├── docs/                   # GitHub Pages site and editorial template
├── tests/                  # Offline unit tests
├── requirements.txt
└── LICENSE
```

## Scope

This public repository is a cleaned, portable version of the production renderer. Script writing, translation, and image generation are performed by an external AI assistant and are documented as an editorial workflow. Uploading to social platforms is outside this repository.

## License and credits

Code is released under the [MIT License](LICENSE). The guqin recordings are by Charlie Huang, from Wikimedia Commons, under **CC BY 2.5**; see [assets/bgm/CREDITS.md](assets/bgm/CREDITS.md). The illustrations and rendered media are excluded from the MIT license. If you publish videos using the recordings, include the required attribution and follow each platform's AI-content disclosure rules.

## 中文说明

本项目是 **清心国学社** 与 **Ink & Dao** 使用的中英文国学短视频生产管线。输入 JSON 分镜和水墨插画，即可生成 1080×1920 竖屏视频、封面、字幕和多平台发布文案。

- 中英文版本共用插画，分别生成配音和字幕；英文版会在古文译文上方显示中文原文。
- 背景音乐支持真实古琴录音和合成五声音阶，并会在人声出现时自动压低。
- 脚本撰写、英文改编和插画生成由外部 AI 助手完成；本仓库负责可重复的渲染与检查。
- 所有内容在发布前都需要人工审核，代码不会自动上传。

安装依赖后运行 `python build_bilingual.py examples/ep20 --no-topics-update`，即可一次生成中英文两版。只想离线查看封面和文案，可加上 `--cover-only`。
