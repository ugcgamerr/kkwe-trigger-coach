"""Read-only discovery of the running Windows editor and its official local MCP."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

from scan_editor import MCP


def endpoints():
    if os.name != "nt":
        raise ValueError("自动发现适用于 Windows，可通过 --editor-url 指定本机编辑器。")
    script = Path(__file__).with_name("editor-ports.ps1")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(script)],
                            capture_output=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise ValueError("Windows 未能读取编辑器监听信息。请核对 KKWE 启动日志中的 MCP server port。")
    return json.loads(result.stdout.decode("utf-8-sig"))


def map_at(url):
    client = MCP(url, timeout=2)
    info = client.call("get_map_info", {})
    if not isinstance(info, dict) or not info.get("map_name"):
        raise ValueError("编辑器未返回地图名。请先打开目标地图。")
    return info["map_name"]


def connect(url=None):
    if url:
        return url, map_at(url)
    rows = endpoints()
    if not rows:
        raise ValueError("未发现 KKWE 监听端口。查当前地图时请先打开目标地图。")
    found = {}
    for row in rows:
        address = row["url"]
        key = (row["pid"], urlsplit(address).port)
        if key in found:
            continue
        try:
            found[key] = (address, map_at(address))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    if not found:
        raise ValueError("已发现编辑器，官方接口未返回地图。请打开目标图，核对启动日志中的 MCP server port。")
    if len(found) > 1:
        items = "；".join(f"{name} {address}" for address, name in found.values())
        raise ValueError("存在多个可用连接，请按目标地图指定 --editor-url：" + items)
    return next(iter(found.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="检查 Python、KKWE 官方接口和当前地图")
    parser.add_argument("--editor-url")
    args = parser.parse_args()
    print("Python", sys.version.split()[0])
    try:
        address, name = connect(args.editor_url)
        print(f"KKWE 已连接，当前地图「{name}」，地址 {address}")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
