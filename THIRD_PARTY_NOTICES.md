# Third-party notices

This software is distributed under the MIT License. The Windows release package also bundles the following third-party components, which remain under their own licenses.

## FFmpeg

The Windows portable package includes FFmpeg 7.1 essentials build by Gyan Doshi (`ffmpeg.exe`), built with `--enable-gpl --enable-version3` and additional libraries. It is distributed under the GNU General Public License version 3.

- Project: <https://ffmpeg.org/>
- Windows build and source information: <https://www.gyan.dev/ffmpeg/builds/>
- License text: [docs/licenses/GPL-3.0.txt](docs/licenses/GPL-3.0.txt)

## Python and Python packages

The portable package includes Python 3.12 and packages installed from [requirements.txt](requirements.txt), including FastAPI, uvicorn, httpx, yt-dlp, Playwright, faster-whisper, RapidOCR, python-docx, jieba and their dependencies. Each component remains under its own license. The Python license is included at `runtime/LICENSE.txt`.

## faster-whisper Base model

The portable package includes the Systran faster-whisper Base model for local speech recognition. See the upstream model card and license before redistribution.

## Notes

The source repository does not include FFmpeg, the speech model, Python runtimes or Python wheels. They are only included in the packaged Windows release for convenience. No user database, cookies, API keys, downloaded videos, reports or other personal data are included in the package.
