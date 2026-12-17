from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime" / "python.exe"
if not RUNTIME.exists():
    RUNTIME = Path(sys.executable)

os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

# Imports after ROOT is known. These do not import app.config until a child is
# launched, so they won't create the wrong data directory.
from app.accounts import config_dir, ensure_account_dirs, ensure_config, user_data_dir  # noqa: E402

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _create_kill_on_close_job():
    """Windows Job Object: closing the launcher also closes its children.

    A console window can be closed without Python running its `finally` block.
    Without this, the hub/backend processes could remain in the background.
    """
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_ulonglong),
                ("WriteOperationCount", ctypes.c_ulonglong),
                ("OtherOperationCount", ctypes.c_ulonglong),
                ("ReadTransferCount", ctypes.c_ulonglong),
                ("WriteTransferCount", ctypes.c_ulonglong),
                ("OtherTransferCount", ctypes.c_ulonglong),
            ]

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD
        ]
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            return None
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
        kernel32.SetInformationJobObject(
            handle, 9, ctypes.byref(info), ctypes.sizeof(info)
        )
        return kernel32, handle
    except Exception:
        return None


def _assign_to_job(job, proc: subprocess.Popen) -> None:
    if not job:
        return
    try:
        kernel32, handle = job
        kernel32.AssignProcessToJobObject(handle, int(proc._handle))
    except Exception:
        pass


def _copy_models(base: Path) -> Path:
    """Keep the bundled Base model shared for both accounts, outside Program Files."""
    target = base / "models"
    sentinel = target / "models--Systran--faster-whisper-base"
    source = ROOT / "models"
    if not sentinel.exists() and source.exists():
        print("首次启动：复制语音模型…")
        target.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target, dirs_exist_ok=True)
    return target


def _wait(url: str, timeout: float = 35) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1):
                return True
        except Exception:
            time.sleep(0.35)
    return False


def _log(name: str):
    logs = config_dir() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    return open(logs / f"{name}.log", "a", encoding="utf-8")


def _port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def _stack_ready(accounts: list[dict]) -> bool:
    if not _wait("http://127.0.0.1:8765/health", timeout=1.5):
        return False
    return all(_wait(f"http://127.0.0.1:{a['port']}/api/health", timeout=1.5) for a in accounts)


def _show_error(message: str) -> None:
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, message, "观析", 0x10)
    except Exception:
        pass


def _edge_app(url: str, base: Path) -> bool:
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
    ]
    edge = next((p for p in candidates if p.exists()), None)
    if not edge:
        return False
    try:
        profile = base / "edge-app"
        profile.mkdir(parents=True, exist_ok=True)
        proc = subprocess.Popen(
            [
                str(edge),
                f"--app={url}",
                "--window-size=1400,900",
                f"--user-data-dir={profile}",
                "--no-first-run",
                "--no-default-browser-check",
            ]
        )
        proc.wait()
        return True
    except Exception:
        return False


def _window_close_behavior() -> str:
    import json
    import sqlite3

    try:
        db = Path(os.getenv("LOCALAPPDATA", "")) / "Guanxi" / "users" / "account1" / "guanxi.db"
        if db.exists():
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            row = con.execute("SELECT value FROM settings WHERE key='close_behavior'").fetchone()
            con.close()
            if row:
                return str(json.loads(row[0]) or "close")
    except Exception:
        pass
    return "close"


def _desktop_window(url: str, base: Path, procs: list[tuple[str, subprocess.Popen]]) -> bool:
    """Open a real desktop window (WebView2), never a browser tab."""
    try:
        import webview

        webview.settings["ALLOW_DOWNLOADS"] = True
        window = webview.create_window(
            "观析 · 视频内容分析",
            url,
            width=1400,
            height=900,
            min_size=(1000, 680),
            text_select=True,
        )

        def on_closing():
            if _window_close_behavior() == "minimize":
                try:
                    window.minimize()
                except Exception:
                    pass
                return False
            return True

        window.events.closing += on_closing
        state = {"dead": ""}

        def watch_children() -> None:
            while state["dead"] == "":
                time.sleep(1)
                for label, proc in procs:
                    if proc.poll() is not None:
                        state["dead"] = label
                        try:
                            window.destroy()
                        except Exception:
                            pass
                        return

        if procs:
            threading.Thread(target=watch_children, name="guanxi-window-watch", daemon=True).start()
        storage = base / "webview"
        storage.mkdir(parents=True, exist_ok=True)
        webview.start(private_mode=False, storage_path=str(storage))
        if state["dead"]:
            _show_error(
                "观析的本地服务已停止。\n\n"
                "请重新双击桌面“观析”启动。\n"
                f"日志目录：{base / 'logs'}"
            )
        return True
    except Exception as exc:
        print(f"桌面窗口启动失败：{exc}")
        try:
            (base / "logs").mkdir(parents=True, exist_ok=True)
            with open(base / "logs" / "window.log", "a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} desktop window failed: {exc}\n")
        except Exception:
            pass
        return False


def _browser_fallback(url: str) -> None:
    webbrowser.open(url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass


def main() -> None:
    no_window = "--no-window" in sys.argv or "--no-browser" in sys.argv
    base = config_dir()
    base.mkdir(parents=True, exist_ok=True)
    data = ensure_config()
    ensure_account_dirs(data)

    if _stack_ready(data["accounts"]):
        # A previous instance is healthy: do not start a second stack.
        if no_window:
            print("观析已经在运行。")
            return
        if _desktop_window("http://127.0.0.1:8765", base, []):
            return
        if _edge_app("http://127.0.0.1:8765", base):
            return
        _browser_fallback("http://127.0.0.1:8765")
        return

    occupied = [str(port) for port in [8765, *[a["port"] for a in data["accounts"]]] if _port_open(port)]
    if occupied:
        raise RuntimeError(
            f"端口 {', '.join(occupied)} 被占用。\n\n"
            "可能是旧版观析还在运行。请先双击开始菜单里的“停止观析”，"
            "再重新打开观析。"
        )

    model_dir = _copy_models(base)

    common = os.environ.copy()
    common.update(
        {
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
            "HF_ENDPOINT": "https://hf-mirror.com",
            "HF_HUB_DISABLE_XET": "1",
            "GUANXI_MODEL_DIR": str(model_dir),
            "GUANXI_HUB_URL": "http://127.0.0.1:8765",
            "GUANXI_CONFIG_DIR": str(base),
        }
    )

    procs: list[tuple[str, subprocess.Popen]] = []
    job = _create_kill_on_close_job()
    print("正在启动账户服务…")
    try:
        for account in data["accounts"]:
            env = common.copy()
            env.update(
                {
                    "GUANXI_DATA_DIR": str(user_data_dir(account["id"])),
                    "GUANXI_ACCOUNT_ID": account["id"],
                    "GUANXI_ACCOUNT_NAME": account["display_name"],
                    "GUANXI_AUTH_SECRET": data["secret"],
                    "GUANXI_PORT": str(account["port"]),
                }
            )
            log = _log(account["id"])
            proc = subprocess.Popen(
                [
                    str(RUNTIME),
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(account["port"]),
                    "--log-level",
                    "warning",
                ],
                cwd=str(ROOT),
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
            )
            _assign_to_job(job, proc)
            procs.append((f"account:{account['id']}", proc))

        hub_log = _log("hub")
        hub = subprocess.Popen(
            [
                str(RUNTIME),
                "-m",
                "uvicorn",
                "hub:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8765",
                "--log-level",
                "warning",
            ],
            cwd=str(ROOT),
            env=common,
            stdout=hub_log,
            stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW,
        )
        _assign_to_job(job, hub)
        procs.append(("hub", hub))

        if not _wait("http://127.0.0.1:8765/health", timeout=45):
            raise RuntimeError(
                "账户页面没有响应。\n\n"
                f"请查看日志目录：{base / 'logs'}\n"
                "常见原因是 8765 / 8766 / 8767 端口被占用。"
            )
        failed = []
        for account in data["accounts"]:
            if not _wait(f"http://127.0.0.1:{account['port']}/api/health", timeout=45):
                failed.append(account["display_name"])
        if failed:
            raise RuntimeError(
                f"账户服务未启动：{'、'.join(failed)}。\n\n"
                f"请查看日志目录：{base / 'logs'}"
            )
        print("")
        print("  观析已启动：http://127.0.0.1:8765")
        print("  首次登录账号见安装目录「账户信息.txt」")
        print("  关闭窗口即可停止软件。")
        print("")

        if no_window:
            # Service-only mode for diagnostics / automated tests.
            while True:
                time.sleep(1)
                for label, proc in procs:
                    if proc.poll() is not None:
                        print(f"{label} 已退出。正在停止其他服务…")
                        return
        elif _desktop_window("http://127.0.0.1:8765", base, procs):
            return
        elif _edge_app("http://127.0.0.1:8765", base):
            return
        else:
            _show_error(
                "无法创建桌面窗口，已改用浏览器打开。\n\n"
                "如果浏览器也无法打开，请确认 Windows 已安装 Edge WebView2。"
            )
            _browser_fallback("http://127.0.0.1:8765")
            return
    except KeyboardInterrupt:
        pass
    finally:
        for _, proc in procs:
            if proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
        deadline = time.time() + 5
        for _, proc in procs:
            try:
                proc.wait(timeout=max(0.1, deadline - time.time()))
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        base = config_dir()
        try:
            (base / "logs").mkdir(parents=True, exist_ok=True)
            with open(base / "logs" / "startup.log", "a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {type(exc).__name__}: {exc}\n")
        except Exception:
            pass
        _show_error(f"观析启动失败：\n\n{exc}\n\n日志目录：{base / 'logs'}")
        raise
