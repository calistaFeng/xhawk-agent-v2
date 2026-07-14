#!/usr/bin/env python3
"""验证 NebulaGraph 服务是否正常运行。"""

import sys
import urllib.request


def _configure_console() -> None:
    """将 Windows 控制台输出切到 UTF-8，避免中文执行日志乱码。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


def check_service(name: str, port: int) -> bool:
    """检查服务端口是否可访问。"""
    url = f"http://localhost:{port}/status"
    try:
        response = urllib.request.urlopen(url, timeout=5)
        content = response.read().decode()
        if "running" in content:
            print(f"✓ {name}: running")
            return True
        print(f"✗ {name}: unexpected response (port {port})")
        return False
    except Exception as e:
        print(f"✗ {name}: not responding (port {port}) - {str(e)}")
        return False


def check_studio() -> bool:
    """检查 NebulaGraph Studio 是否可访问。"""
    url = "http://localhost:7001"
    try:
        response = urllib.request.urlopen(url, timeout=5)
        if response.status == 200:
            print("✓ NebulaGraph Studio: accessible")
            return True
        print(f"✗ NebulaGraph Studio: status {response.status}")
        return False
    except Exception as e:
        print(f"✗ NebulaGraph Studio: not accessible - {str(e)}")
        return False


def main() -> int:
    """验证 NebulaGraph 相关服务是否可访问。"""
    _configure_console()
    print("=" * 50)
    print("NebulaGraph 服务验证")
    print("=" * 50)

    services = [
        ("NebulaGraph Metad", 19559),
        ("NebulaGraph Graphd", 19669),
        ("NebulaGraph Storaged", 19779),
    ]

    all_ok = True

    for name, port in services:
        if not check_service(name, port):
            all_ok = False

    if not check_studio():
        all_ok = False

    print("=" * 50)
    if all_ok:
        print("✓ 所有 NebulaGraph 服务运行正常！")
        print("\n访问地址：")
        print("  - NebulaGraph Studio: http://localhost:7001")
        print("  - Graph Service: localhost:9669")
        print("\n连接信息：")
        print("  - 用户名: root")
        print("  - 密码: nebula")
        return 0
    else:
        print("✗ 部分服务未正常运行，请检查容器日志")
        return 1


if __name__ == "__main__":
    sys.exit(main())
