# Video Content Analyzer

A local-first Windows workbench that turns a Douyin, Xiaohongshu or Bilibili link into a **verifiable report** built from the actual video — not from its title, cover or description.

The app downloads the media, transcribes the audio, extracts frames, runs OCR, optionally uses a vision model, and archives the structured report for later reading and export.

[中文说明](README.zh-CN.md)

## What it does

- **Real media first.** Downloads the actual MP4 (or Douyin image-note images) before analysis. A report is only produced after the real content has been processed.
- **Transcription + visual evidence.** Local ASR with faster-whisper, evenly sampled key frames, RapidOCR text recognition, and optional vision-model descriptions.
- **Structured reports.** Generates a one-sentence summary, key points, glossary, actionable steps, a content tree, keywords, and the original source link. Reports include viewing evidence such as media size, hash, duration, transcript length and OCR coverage.
- **Manual single-link analysis.** Accepts full share text and extracts the link automatically. Supports creator profile links and single-video links.
- **Batch queue and quick mode.** Process multiple links one by one, with per-item status and failure reasons. Quick mode reduces frame count and decoding time while still downloading, transcribing and producing a report.
- **Creator monitoring.** Watches up to 50 creators, with per-creator keywords, archive folders, check intervals, deduplication and separate hit / not-hit / failed / baseline records. Runs while the app is open.
- **Douyin Likes.** Shows a configurable number of your own liked works and lets you choose which ones to analyze.
- **Library and document center.** Categorizes, folds, favorites, pins and deletes analyzed content; exports Markdown and Word reports with screenshots.
- **Local data.** Databases, cookies, downloads, frames and reports stay under the local `%LOCALAPPDATA%\Guanxi` directory.

## Pipeline

```text
link / share text
      ↓
resolve platform, video id and author
      ↓
download real video (ffmpeg-validated) or image note
      ↓
extract audio → faster-whisper transcription
      ↓
sample key frames → RapidOCR → optional vision model
      ↓
evidence check → AI structured analysis
      ↓
report (Markdown / Word) + frames + JSON + archive
```

If a required step fails, the item is marked as **not successfully analyzed**. The app does not silently invent a report from metadata.

## Requirements

- Windows 10 or 11
- Python 3.12 for running from source
- ffmpeg: put `ffmpeg.exe` at `tools/ffmpeg.exe`, or make it available on `PATH`
- Microsoft Edge (Playwright uses the installed Edge for browser-based flows)
- Optional: a DeepSeek-compatible API key and/or a vision model API key, configured in the app settings

The Base faster-whisper model is downloaded on first use when running from source. Packaged builds include it.

## Run from source

```powershell
git clone https://github.com/JustinGao0O1/video-content-analyzer.git
cd video-content-analyzer
py -3.12 -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

Then open <http://127.0.0.1:8765>. `python run.py --no-browser` starts without opening a browser tab.

On first launch the app creates two local accounts: `account1` / `Guanxi@2026A` and `account2` / `Guanxi@2026B`. Change the password after signing in. Both accounts keep separate databases, reports and login sessions.

On a packaged Windows build, double-click `启动.bat`. See the Releases page for downloadable builds.

## Configuration

Open **设置 (Settings)** in the app to configure the text and vision models and platform login.

Useful environment variables when running from source:

| Variable | Purpose | Default |
| --- | --- | --- |
| `GUANXI_DATA_DIR` | Database, media, browser profiles, reports | `data/` next to the project |
| `GUANXI_PORT` | Local HTTP port | `8765` |
| `GUANXI_HOST` | Local bind address | `127.0.0.1` |
| `GUANXI_MODEL_DIR` | Local speech-model directory | `models/` |
| `GUANXI_WORKERS` | Analysis worker count | `2` |

API keys and login state are stored locally. They are never included in the repository.

## Data and privacy

- All work runs locally. There is no project telemetry.
- `data/`, `.venv/`, `models/` and third-party binaries such as ffmpeg are excluded from Git.
- When you enable a cloud analysis model, the transcript / OCR text and the prompts needed for that analysis are sent to the model provider you configured.
- Platform login opens a visible browser window and stores the resulting session locally. Revoke or clear it in the app when needed.
- The app reads publicly accessible pages and media; it does not make them public or grant redistribution rights.

## Known limitations

- Platforms change pages and anti-bot rules frequently. A platform may require a fresh login or reject a download; the app marks that item as failed rather than faking success.
- Comments are only shown when the platform actually returns them. Missing comments are reported as unavailable.
- ASR, OCR and model summaries can be wrong. Numbers, claims and quotations in a report should be checked against the original video and the linked source.
- AI-generated reports are research aids, not verified facts or professional advice.

## Disclaimer

This project is not affiliated with Douyin, Xiaohongshu, Bilibili, DeepSeek or any other platform or model provider. Use it only for content you have the right to access and analyze, follow each platform's terms and applicable copyright law, and do not redistribute downloaded media without permission.

## Third-party components

FastAPI, uvicorn, httpx, yt-dlp, Playwright, faster-whisper, RapidOCR, python-docx, jieba, and ffmpeg. Native installers / portable packages may include third-party binaries under their own licenses; see the notices shipped with those builds and the upstream projects for details.

## License

MIT — see [LICENSE](LICENSE).

## Contributing

Issues and pull requests are welcome. Please do not include cookies, API keys, downloaded media, real reports or other private data in an issue or pull request.
