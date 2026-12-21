"""Windows portable launchers. Never import the developer checkout or its settings."""

import argparse
import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path

PROGRAM = Path(__file__).resolve().parent
ROOT = PROGRAM.parent


def configure():
    os.chdir(ROOT)
    for name in list(os.environ):
        if name.upper().startswith(("DEEPSEEK_", "WENDENG_", "LANGSMITH_", "LANGCHAIN_")):
            del os.environ[name]
    import llm

    llm.ENV_FILE = ROOT / ".env"


def local(open_browser):
    import uvicorn

    from app import app

    with socket.socket() as sock:
        # Bind before opening the browser so an existing copy cannot be mistaken for this one.
        # A stable origin keeps the teacher's browser draft available between sessions.
        if (PROGRAM / "ui/dist/assets/review.html").is_file():
            try:
                sock.bind(("127.0.0.1", 18765))
            except OSError:
                sock.bind(("127.0.0.1", 0))
        else:
            sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
        server = uvicorn.Server(
            uvicorn.Config(app, access_log=False, proxy_headers=False, log_level="warning")
        )
        done = threading.Event()

        def ready():
            while not done.wait(0.1):
                if server.started:
                    print(f"问灯已启动。浏览器没有自动打开时，请访问 {url}", flush=True)
                    print("使用期间请保留本窗口。按 Ctrl+C 停止。", flush=True)
                    if open_browser:
                        webbrowser.open(url)
                    return

        threading.Thread(target=ready, daemon=True).start()
        try:
            server.run(sockets=[sock])
        finally:
            done.set()
        if not server.started:
            raise SystemExit(1)


def invite_teacher():
    import invite
    import llm

    if not llm.settings()[0]:
        print("请先在自己的电脑上双击 settings.bat，在第一行等号后填入个人密钥并保存。")
        return
    print("问灯 · 单人邀请（最多 2 小时，最多 60 次模型请求，含重试）")
    print("将通过 localhost.run 中转一个独立的体验班。只用虚构内容。")
    print("费用由本机 DeepSeek 账户承担。请仅在你有权使用的个人电脑及网络上运行。")
    if input("输入 1 并回车开始，直接回车取消  ").strip() == "1":
        try:
            invite.launch(invite.ALTERNATE)
        except invite.LinkError as exc:
            print(f"连接失败。{exc}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    if (PROGRAM / "invite.py").is_file():
        parser.add_argument("--invite", action="store_true")
    args = parser.parse_args()
    configure()
    if getattr(args, "invite", False):
        invite_teacher()
    else:
        local(not args.no_browser)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        pass
    except PermissionError:
        sys.exit("无法写入本地资料。请将整个压缩包解压至有写入权限的个人文件夹后再启动。")
