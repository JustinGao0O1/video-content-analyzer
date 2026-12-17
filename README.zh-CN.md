# Video Content Analyzer · 中文说明

[English](README.md)

一个本地优先的 Windows 视频内容分析工作台：把抖音、小红书或 B 站链接，变成一份**基于真实视频内容、可核验的报告**，而不是照标题、封面和简介编出来的摘要。

程序会先下载真实媒体，再转写音频、抽取关键帧、OCR 识别画面文字，可选调用视觉模型；最终生成并归档结构化报告。

## 主要功能

- **先真实观看，再分析。** 必须拿到实际 MP4（或抖音图文笔记的图片）才开始后续处理；没有真实内容证据就不生成报告。
- **转写 + 画面证据。** faster-whisper 本地语音转写，均匀抽取关键帧，RapidOCR 识别画面文字，可接视觉模型。
- **结构化报告。** 一句话主旨、核心要点、关键概念、可操作建议、内容树、关键字、原始链接；附媒体大小、哈希、时长、转写字数、OCR 命中等观看凭证。
- **手动单条解析。** 支持整段分享文案，自动提取链接；支持创作者主页和单条视频链接。
- **批量队列 / 极速解析。** 批量逐个处理并显示每条状态与失败原因；极速模式减少抽帧和转写耗时，仍然真实下载与生成报告。
- **创作者监控。** 最多监控 50 个创作者，支持每位独立的关键词、归档文件夹、检查间隔、去重，以及命中 / 未命中 / 失败 / 历史基线记录。软件运行期间自动调度。
- **抖音「我的喜欢」。** 显示自己账号的喜欢作品，可设置显示数量并挑选需要分析的作品。
- **内容库 / 文档中心。** 分类、文件夹、收藏、置顶、删除；导出带真实截图的 Markdown / Word 报告。
- **数据默认留在本机。** 数据库、Cookie、下载缓存、关键帧和报告保存在本地 `%LOCALAPPDATA%\Guanxi`。

## 工作流程

```text
链接 / 分享文案
    ↓
识别平台、视频 ID、作者
    ↓
下载真实视频（ffmpeg 校验）或图文笔记图片
    ↓
分离音轨 → faster-whisper 语音转写
    ↓
均匀抽帧 → RapidOCR → 可选视觉模型
    ↓
观看证据检查 → AI 结构化分析
    ↓
报告（Markdown / Word）+ 关键帧 + JSON + 归档
```

任何必要步骤失败，记录会明确标记为「未成功分析」，不会拿页面元数据硬凑报告。

## 环境要求

- Windows 10 / 11
- 从源码运行：Python 3.12
- ffmpeg：放到 `tools/ffmpeg.exe`，或加入 `PATH`
- Microsoft Edge（Playwright 使用本机 Edge 完成浏览器流程）
- 可选：DeepSeek 兼容 API Key 和/或视觉模型 API Key，在软件设置中填写

从源码首次运行时会下载 faster-whisper Base 模型；安装包已内置。

## 从源码运行

```powershell
git clone https://github.com/JustinGao0O1/video-content-analyzer.git
cd video-content-analyzer
py -3.12 -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

浏览器打开 <http://127.0.0.1:8765>。`python run.py --no-browser` 可只启动服务不自动打开页面。

首次启动会创建两个本地账户：`account1` / `Guanxi@2026A`、`account2` / `Guanxi@2026B`。登录后请修改密码。两个账户的数据库、报告和平台登录状态互相独立。

Windows 打包版直接双击 `启动.bat`。可在 Releases 页面下载打包版本。

## 设置

在软件「设置」页填写文本模型 / 视觉模型和平台登录。

从源码运行时可用的环境变量：

| 变量 | 用途 | 默认值 |
| --- | --- | --- |
| `GUANXI_DATA_DIR` | 数据库、媒体、浏览器配置、报告 | 项目下 `data/` |
| `GUANXI_PORT` | 本地 HTTP 端口 | `8765` |
| `GUANXI_HOST` | 本地监听地址 | `127.0.0.1` |
| `GUANXI_MODEL_DIR` | 本地语音模型目录 | `models/` |
| `GUANXI_WORKERS` | 分析工作线程数 | `2` |

API Key、登录状态、Cookie 都只保存在本机，不提交到仓库。

## 数据与隐私

- 所有处理在本机运行，项目不带遥测。
- `data/`、`.venv/`、`models/`、`tools/ffmpeg.exe` 等不进入 Git。
- 如果启用了云端分析模型，完成本次分析所需的转写 / OCR 文本和提示词会发送到你配置的模型服务商。
- 平台登录会打开可见浏览器窗口，登录状态只存本地；可在软件中随时退出登录。
- 程序只访问公开页面与媒体，不会让你获得转载或再分发内容的授权。

## 已知限制

- 平台页面和风控变化频繁，可能需要重新登录，或直接拒绝下载；失败会如实标记，不会伪造成功。
- 评论区只有在平台实际返回数据时才会显示；拿不到时会注明未获取。
- 语音转写、OCR 和模型总结都可能出错；报告中的数字、结论和引语应回看原视频或原始链接核实。
- AI 报告只作研究辅助，不是经过核实的事实，也不构成专业建议。

## 免责声明

本项目与抖音、小红书、哔哩哔哩、DeepSeek 或任何平台 / 模型服务商均无关联。请只分析你有权访问的内容，遵守平台条款和版权法律，不要未经许可转发下载的媒体。

## 第三方组件

FastAPI、uvicorn、httpx、yt-dlp、Playwright、faster-whisper、RapidOCR、python-docx、jieba、ffmpeg。安装包可能包含按各自许可证分发的第三方二进制，具体以其上游许可证和随包声明为准。

## 开源协议

MIT，见 [LICENSE](LICENSE)。

## 参与贡献

欢迎提 Issue 和 Pull Request。请不要在 Issue、截图或 PR 里放入 Cookie、API Key、下载的视频、真实报告或任何私人数据。
