#!/usr/bin/env python3
"""
启动 RAG 工作台本地服务，并自动打开浏览器。

默认行为：
1. 刷新工作台 bundle（可跳过）
2. 在项目根目录启动 http://127.0.0.1:8765
3. 自动打开 generators/rag/rag_workspace.html
"""

from __future__ import annotations

import argparse
import http.server
import os
import socketserver
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYTHON = sys.executable or "python3"
PORT = 8765


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return


def refresh_bundle(skip_build: bool) -> None:
    cmd = [PYTHON, "generators/rag/refresh_rag_workspace.py"]
    if skip_build:
        cmd.append("--skip-build")
    env = os.environ.copy()
    env.setdefault("PYTHONPYCACHEPREFIX", "/tmp")
    subprocess.run(cmd, cwd=ROOT, env=env, check=True)


def serve_forever() -> None:
    os.chdir(ROOT)
    with socketserver.TCPServer(("127.0.0.1", PORT), QuietHandler) as httpd:
        url = f"http://127.0.0.1:{PORT}/generators/rag/rag_workspace.html"
        print(f"✓ RAG 工作台已启动：{url}")
        print("  按 Ctrl+C 结束服务")
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
        httpd.serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description="启动 RAG 工作台本地服务")
    parser.add_argument("--skip-refresh", action="store_true", help="跳过刷新 bundle，直接启动页面")
    args = parser.parse_args()

    if not args.skip_refresh:
        refresh_bundle(skip_build=True)
    serve_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已停止 RAG 工作台服务")
