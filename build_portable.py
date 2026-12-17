"""Build the Windows multi-account distribution and source zip.

The distribution is self-contained: Python 3.12 runtime + all wheels + ffmpeg
+ the Base Whisper model. It includes no user data, cookies or accounts.json;
those are created under %LOCALAPPDATA%\\Guanxi on first launch.
"""
from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE_PYTHON = Path(r"C:\Users\高\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python")
DIST = Path(r"D:\高\观析多账户版")
ZIP = Path(r"D:\高\观析-多账户版-Windows.zip")
TOP = "观析"
APP_MODEL = "models--Systran--faster-whisper-base"


def safe_rmtree(path: Path) -> None:
    resolved = path.resolve()
    if resolved != DIST.resolve():
        raise SystemExit(f"refusing to remove unexpected path: {resolved}")
    if path.exists():
        shutil.rmtree(path)


def ignore_factory(*exclude_names: str):
    excluded = set(exclude_names)

    def _ignore(directory: str, names: list[str]):
        out = []
        for name in names:
            if name in excluded or name == "__pycache__" or name.endswith(".pyc"):
                out.append(name)
        return out

    return _ignore


def copy_stdlib(src: Path, dst: Path) -> None:
    skip = {
        "site-packages", "__pycache__", "test", "tests", "idlelib", "ensurepip",
        "tkinter", "turtledemo", "lib2to3", "venv",
    }
    shutil.copytree(src, dst, dirs_exist_ok=True, ignore=ignore_factory(*skip))


def copy_site_packages(src: Path, dst: Path) -> None:
    exclude = {"pip", "imageio_ffmpeg"}
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.name in exclude or item.name.startswith(("pip-", "imageio_ffmpeg-")):
            continue
        target = dst / item.name
        if item.is_dir():
            shutil.copytree(item, target, dirs_exist_ok=True, ignore=ignore_factory(*exclude))
        else:
            shutil.copy2(item, target)


def write_text(path: Path, text: str, bom: bool = False) -> None:
    path.write_text(text, encoding="utf-8-sig" if bom else "utf-8")


def main() -> None:
    for p in (BASE_PYTHON, ROOT / ".venv" / "Lib" / "site-packages", ROOT / "tools" / "ffmpeg.exe"):
        if not p.exists():
            raise SystemExit(f"missing build input: {p}")
    safe_rmtree(DIST)
    DIST.mkdir(parents=True)

    print("copy application ...")
    shutil.copytree(ROOT / "app", DIST / "app", ignore=ignore_factory("__pycache__"))
    for name in ("hub.py", "start_app.py", "run.py", "README.md", "README.zh-CN.md", "LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copy2(ROOT / name, DIST / name)
    shutil.copytree(ROOT / "tools", DIST / "tools", ignore=ignore_factory())
    if (ROOT / "docs").exists():
        # Screenshots in the working tree may contain personal data; only ship
        # the app icon and license texts in the release folder.
        shutil.copytree(ROOT / "docs", DIST / "docs", ignore=shutil.ignore_patterns("*.png"))

    print("copy Python runtime ...")
    runtime = DIST / "runtime"
    runtime.mkdir()
    for name in (
        "python.exe", "pythonw.exe", "python3.dll", "python312.dll",
        "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt",
    ):
        src = BASE_PYTHON / name
        if src.exists():
            shutil.copy2(src, runtime / name)
    system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    for name in (
        "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
        "msvcp140_atomic_wait.dll", "msvcp140_codecvt_ids.dll",
        "concrt140.dll", "vcomp140.dll", "vcruntime140_threads.dll",
    ):
        src = system32 / name
        if src.exists():
            shutil.copy2(src, runtime / name)
    shutil.copytree(BASE_PYTHON / "DLLs", runtime / "DLLs", dirs_exist_ok=True)
    (runtime / "Lib").mkdir()
    copy_stdlib(BASE_PYTHON / "Lib", runtime / "Lib")
    copy_site_packages(ROOT / ".venv" / "Lib" / "site-packages", runtime / "Lib" / "site-packages")

    print("copy Base Whisper model ...")
    src_model = ROOT / "models" / APP_MODEL
    if not src_model.exists():
        raise SystemExit("Base Whisper model cache is missing")
    shutil.copytree(src_model, DIST / "models" / APP_MODEL, dirs_exist_ok=True)

    print("write launchers ...")
    write_text(DIST / "启动.bat", """@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONDONTWRITEBYTECODE=1"
set "HF_ENDPOINT=https://hf-mirror.com"
set "HF_HUB_DISABLE_XET=1"
set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
start "" "%~dp0runtime\\pythonw.exe" "%~dp0start_app.py"
exit /b
""")
    write_text(DIST / "打开界面.bat", """@echo off
start "" "http://127.0.0.1:8765"
""")
    stop_cmd = """@echo off
chcp 65001 >nul
powershell -NoProfile -Command "$ports=@(8765,8766,8767); foreach($port in $ports){$c=Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue; if($c){$c.OwningProcess|Sort-Object -Unique|ForEach-Object{Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue}}}; Write-Host 'Guanxi stopped.'"
"""
    write_text(DIST / "停止.bat", stop_cmd + "pause\n")
    write_text(DIST / "停止静默.bat", stop_cmd)
    write_text(DIST / "账户信息.txt", """观析 · 初始账户

账户一
  用户名：account1
  密码：Guanxi@2026A

账户二
  用户名：account2
  密码：Guanxi@2026B

首次登录后请点击左下角“账户设置”修改密码。
两个账户的数据库、报告、Cookie 和视频缓存完全分开。
""", bom=True)
    write_text(DIST / "使用说明.txt", """观析 · 视频内容分析（Windows 多账户版）

【第一次使用】
1. 把整个压缩包解压到桌面或文档文件夹。
   不要解压到 C:\\Program Files，那里可能没有写入权限。
2. 双击“启动.bat”，等几秒。
3. 会打开“观析”软件窗口（不是浏览器标签页）。
4. 在窗口里选择账户一或账户二，输入密码。
   初始账号和密码见安装目录的“账户信息.txt”。
5. 登录后进入软件，在“设置 → 平台登录”里扫码登录小红书 / 抖音。

【两个账户如何分开】
每个账户有独立的数据库、监控创作者、关键词、报告、
关键帧、平台 Cookie 和视频缓存，目录在：

  %LOCALAPPDATA%\\Guanxi\\users\\account1
  %LOCALAPPDATA%\\Guanxi\\users\\account2

账户之间不会互相看到内容。删除软件不会自动删除这些数据。

【不需要安装】
- 已内置 Python 运行环境、ffmpeg 和 Base 语音模型。
- 不需要安装 Python，不需要运行 pip，不需要单独下载模型。
- 需要 Windows 10/11 64 位，系统自带 Edge / WebView2。
- 新版安装程序会先自动停止旧服务、运行旧版卸载程序，
  并清理旧程序目录、WebView 缓存和旧日志，但不会删除账户数据。

【账号与密码】
- 账户一：account1 / Guanxi@2026A
- 账户二：account2 / Guanxi@2026B
- 登录后点击左下角“账户设置”，可修改密码或退出登录。
- 两个账户可以同时登录，各自的数据互不影响。

【内容库】
- 收藏：点星标；支持只看收藏。
- 置顶：点图钉；置顶视频排在内容库最前。
- 永久删除：删除视频记录、报告、关键帧、归档和视频缓存，
  释放磁盘空间，不能恢复。
- 内容分类：外贸 / 微信小店 / 投流广告 / 认知 / AI / 未分类。
  可按分类筛选；打开报告后也能手动改分类。
- 文件夹：系统自动创建 5 个分类文件夹；也可以新建自定义文件夹、
  绑定分类标签；设为默认后同类视频自动归入。
- 视频详情右侧可以手动换分类或移动文件夹。

【报告结构】
报告只保留以下内容，不再显示视频档案、内容类型、目标受众、
关键词命中、观看取证、完整转写或原始数据：
- 一句话主旨
- 核心要点（3～7 条）
- 关键概念（术语、定义、通俗解释、出现位置）
- 可操作建议 / 步骤（没有方法写“无”）
- 评论区补充与纠错（只使用平台真实返回的评论；没有就明确标记未获取）
- 内容树状图
- 关键字
手动解析页不再显示 9 个整理选项，报告格式固定。
Word / Markdown 导出严格使用这份报告正文，不再附加旧版 9 条内容。

【批量队列】
- 手动解析页切换到“批量队列 · 最多 20 条”。
- 每行粘贴一条视频链接，最多 20 条。
- 提交后按顺序排队处理，前面的完成后自动处理下一条。
- 每条视频单独生成报告；已分析过的视频会自动去重跳过。

【极速解析】
- 手动解析页有“极速解析”按钮。
- 使用 6 张关键帧、快速语音解码，并跳过可选的视觉大模型。
- 仍然会真实下载、转写、OCR 和生成报告，不是用标题补写。
- 适合先快速整理一批；需要更细时可再用普通解析重新分析。

【原视频自动清理】
- 解析会临时下载原始视频。
- 解析并归档完成后，原视频和音轨立即删除。
- 保留报告、关键帧、封面、转写和文档。
- 启动时清理以前已完成解析留下的原视频。
- 只删除软件 media 目录内的文件，不碰电脑上的其他视频。

【最近任务标识】
- 最近任务里每条视频都显示原始网址链接。
- 成功和失败都用原网址标识，不再用数字 ID 或“视频 1/2/3”。
- 点击链接可打开原视频。

【文档中心】
- 每个分类共用一份自动更新的操作文档。
- 先有固定步骤框架，再用解析视频补充；流程用 A→B→C。
- 新视频分析完成后自动更新对应分类文档，旧内容被覆盖。
- 支持查看、下载 Markdown、导出 Word。

【自动个人监督】
- 小红书：直接登录账号，同时监督你的“赞过”和“收藏”两个列表。
  登录后自动识别主页；识别不到时粘贴一次主页链接即可。
- 抖音：固定监督抖音号 23518410565 分享的视频。
- 每 60 秒检查；发现新视频自动加入真实分析队列。
- 第一次开启只建立基线，之后新增内容才分析；已分析过的自动去重。

【监控上限】
- 最多同时监控 50 名博主。
- 达到 50 名后需要先删除一个，才能添加新的。
- 创作者卡片会显示主页头像。

【注意】
- 软件必须保持“观析”窗口运行，关闭后自动监控也会停止。
- 平台验证码/风控需要手动完成，软件不会绕过。
- 分析失败会明确标记“未成功观看/分析”，不会伪造报告。
- 文本分析模型是可选配置；不配置也能用本地原文提取。
- 请只分析你有权访问的内容。
""", bom=True)

    total = sum(p.stat().st_size for p in DIST.rglob("*") if p.is_file())
    print(f"folder: {DIST} ({total / 1024 / 1024:.1f} MB)")
    print("zip ...")
    if ZIP.exists():
        ZIP.unlink()
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
        for p in DIST.rglob("*"):
            if p.is_file():
                z.write(p, Path(TOP) / p.relative_to(DIST))
    print(f"zip: {ZIP} ({ZIP.stat().st_size / 1024 / 1024:.1f} MB)")


if __name__ == "__main__":
    main()
