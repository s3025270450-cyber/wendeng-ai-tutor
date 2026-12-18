"""Start one isolated, time-limited classroom. The user chooses the relay."""

import hashlib
import json
import os
import queue
import re
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path

import httpx
import uvicorn

import llm
import trial

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "tools"
TUNNEL = TOOLS / "cloudflared.exe"
DIGEST = "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264"
CLOUDFLARE = "Cloudflare"
ALTERNATE = "localhost.run"


class LinkError(Exception):
    """A safe diagnostic for the terminal, without raw relay logs or secrets."""


def relay_command(provider, port):
    if provider == CLOUDFLARE:
        if not TUNNEL.is_file() or hashlib.sha256(TUNNEL.read_bytes()).hexdigest() != DIGEST:
            raise LinkError("连接程序缺失或校验失败。请查阅 docs/老师远程体验.md。")
        return [str(TUNNEL), "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"]
    if provider != ALTERNATE:
        raise ValueError("未知线路")
    ssh = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/OpenSSH/ssh.exe"
    if not ssh.is_file():
        raise LinkError("这台电脑缺少 Windows OpenSSH 客户端。请在 Windows 可选功能中安装。")
    # Anonymous forwarding only. Do not load personal SSH configuration or keys.
    options = (
        "BatchMode=yes",
        "IdentityAgent=none",
        "IdentityFile=none",
        "PubkeyAuthentication=no",
        "StrictHostKeyChecking=yes",
        "UserKnownHostsFile=localhost-run.known_hosts",
        "GlobalKnownHostsFile=none",
        "HostKeyAlgorithms=ssh-ed25519",
        "ExitOnForwardFailure=yes",
        "ConnectTimeout=15",
        "ServerAliveInterval=30",
        "ServerAliveCountMax=3",
    )
    return [
        str(ssh),
        "-F",
        "none",
        "-T",
        *[arg for opt in options for arg in ("-o", opt)],
        "-R",
        f"80:127.0.0.1:{port}",
        "nokey@localhost.run",
        "--",
        "--output",
        "json",
    ]


def registered_host(line, provider):
    if provider == CLOUDFLARE:
        match = re.search(r"https://([a-z0-9-]+\.trycloudflare\.com)(?=[\s/]|$)", line)
        return match[1] if match else None
    try:
        event = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(event, dict) or event.get("type") != "run.localhost.tunnel.registered":
        return None
    host = event.get("subject")
    if isinstance(host, str) and re.fullmatch(r"[a-z0-9-]{1,63}\.(?:app\.)?lhr\.life", host):
        return host
    return None


def diagnostic(line):
    line = line.lower()
    if re.search(r"\b429\b|too many requests", line):
        return "临时地址申请被限流（HTTP 429）。请稍后再试，或选另一条线路。"
    if "host key verification failed" in line or "host identification has changed" in line:
        return "中转主机身份校验失败，已停止。请核对服务方的主机密钥。"
    if "no such host" in line or "could not resolve" in line or "getaddrinfo" in line:
        return "域名解析失败。请检查本机 DNS 或换一个可用网络。"
    if "x509:" in line or "certificate verify failed" in line:
        return "中转服务证书校验失败。请检查系统时间和网络设置。"
    if "timeout" in line or "timed out" in line or "deadline exceeded" in line:
        return "连接超时。请检查网络或选另一条线路。"
    if "refused" in line or "forwarding failed" in line or "permission denied" in line:
        return "中转服务拒绝了连接。请检查网络或选另一条线路。"
    status = re.search(r"\bstatus(?: code)?[ :=]+([45]\d\d)\b", line)
    if status:
        return f"中转服务返回 HTTP {status[1]}。请稍后再试。"
    return None


def read_url(proc, provider=CLOUDFLARE, timeout=55):
    results = queue.Queue()

    def read():
        reason = None
        found = False
        try:
            for line in proc.stdout:
                # Keep draining the pipe while the invitation is active.
                if found:
                    continue
                host = registered_host(line, provider)
                if host:
                    found = True
                    results.put(host)
                else:
                    reason = diagnostic(line) or reason
        finally:
            if not found:
                results.put(LinkError(reason or "连接程序退出，未分配网址。请稍后再试。"))

    threading.Thread(target=read, daemon=True).start()
    try:
        result = results.get(timeout=timeout)
    except queue.Empty:
        raise LinkError("等待临时网址超时。请稍后再试，或选另一条线路。") from None
    if isinstance(result, LinkError):
        raise result
    return result


def gate_ready(host):
    # Probe the signed-out route over HTTPS, never submit the invitation code.
    try:
        r = httpx.get(f"https://{host}/api/home", timeout=5, follow_redirects=False)
        return r.status_code == 401 and r.json() == {"detail": "请输入体验码"}
    except (httpx.HTTPError, ValueError):
        return False


def serve(sock, proc, host):
    # Import the app only after selecting the isolated database and access policy.
    db = ROOT / "data" / ("teacher-" + secrets.token_hex(6) + ".db")
    os.environ["WENDENG_DATABASE_URL"] = "sqlite:///" + db.as_posix()
    code = secrets.token_hex(6).upper()
    trial.active = trial.Trial(host, code)
    from app import app

    server = uvicorn.Server(
        uvicorn.Config(app, access_log=False, proxy_headers=False, log_level="warning")
    )

    def monitor():
        ready = False
        deadline = time.monotonic() + 50
        while not server.should_exit:
            if proc.poll() is not None:
                print("中转连接已断开，本次邀请已停止。请重新启动邀请窗口。", flush=True)
                server.should_exit = True
                return
            if time.monotonic() >= trial.active.end:
                print("本次体验已到期。", flush=True)
                server.should_exit = True
                return
            if not ready and server.started:
                if gate_ready(host):
                    if server.should_exit or proc.poll() is not None:
                        server.should_exit = True
                        return
                    ready = True
                    print("\n公网入口及体验码保护检查通过。")
                    print("老师访问地址  https://" + host)
                    print("单独发送体验码  " + code)
                    print("保持电脑联网且不休眠。按 Ctrl+C 停止。到期后自动关闭。")
                    print("本次独立体验数据保存在 " + str(db), flush=True)
                elif time.monotonic() >= deadline:
                    print(
                        "已分配网址，但公网入口验证失败。已停止，请重新打开并换一条线路。",
                        flush=True,
                    )
                    server.should_exit = True
                    return
            time.sleep(1 if ready else 2)

    threading.Thread(target=monitor, daemon=True).start()
    print("已分配临时网址，正在检查公网入口和体验码保护…", flush=True)
    server.run(sockets=[sock])


def launch(provider):
    print(f"正在通过 {provider} 申请临时网址…", flush=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        command = relay_command(provider, sock.getsockname()[1])
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.upper().startswith(("DEEPSEEK_", "WENDENG_", "TUNNEL_", "SSH_"))
        }
        try:
            proc = subprocess.Popen(
                command,
                cwd=TOOLS,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf8",
                errors="replace",
                env=env,
            )
        except OSError:
            raise LinkError("无法启动中转程序，请检查文件和运行权限。") from None
        try:
            host = read_url(proc, provider)
            serve(sock, proc, host)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def main():
    if not llm.settings()[0]:
        print("请先在本机 .env 配置 DeepSeek 密钥。")
        return
    print("问灯 · 单人临时体验（最多 2 小时，最多 60 次模型请求，含重试）")
    print("将新建独立体验班，访问内容经过所选第三方中转。仅使用虚构资料。")
    print("体验码持有人可切换全部虚拟身份。请仅发给一位老师，费用由本机 DeepSeek 账户承担。")
    print("  1  Cloudflare（默认）")
    print("  2  localhost.run（备用，通过 Windows OpenSSH，无需注册）")
    choice = input("按回车选择 1，或输入 2 后回车。其他输入退出  ").strip()
    if choice not in ("", "1", "2"):
        return
    if choice != "2":
        try:
            launch(CLOUDFLARE)
            return
        except LinkError as exc:
            print(f"{CLOUDFLARE} 连接失败。{exc}")
        if input("输入 2 并回车改用 localhost.run 中转，直接回车退出  ").strip() != "2":
            return
    try:
        launch(ALTERNATE)
    except LinkError as exc:
        print(f"{ALTERNATE} 连接失败。{exc}")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        pass
