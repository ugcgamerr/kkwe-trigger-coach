import sys
import sqlite3
import subprocess

from library import ensure_library, INDEX, MANIFEST
from search import KINDS, ROOT, main
from doctor import connect


def check_editor(url=None, required=False):
    try:
        address, name = connect(url)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        if required or url:
            raise RuntimeError('当前地图未确认。' + str(error)) from error
        print('本次使用随包资料。' + str(error), file=sys.stderr)
        return
    print(f'KKWE MCP 已连接，当前地图为「{name}」，地址 {address}。', file=sys.stderr)


def bundled_fetch(tag, asset, limit):
    if asset not in (INDEX, MANIFEST):
        raise ValueError("未知资料附件")
    path = ROOT / 'data' / asset
    if path.stat().st_size > limit:
        raise ValueError("随包资料附件过大")
    return path.read_bytes()


def database(update=False):
    bundled = ROOT / 'references' / 'library.sqlite3'
    if bundled.is_file() and not update:
        return bundled
    path = ensure_library(check_updates=False, fetch=bundled_fetch)
    if update:
        path = ensure_library(force_update=True)
    if not has_gui_case(path):
        path = ensure_library(force_update=True, fetch=bundled_fetch)
    if not has_gui_case(path):
        raise RuntimeError('资料库尚未更新到GUI样例版本，请检查下载连接。当前GUI样例可在 references/bag48-gui.md 中读取。')
    return path


def has_gui_case(path):
    db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    try:
        return db.execute("SELECT 1 FROM entries WHERE kind='实测' AND path='references/bag48-gui.md' LIMIT 1").fetchone() is not None
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main(database,
             kinds=tuple(k for k in KINDS if k != "群问题"), before_search=check_editor)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        sys.exit(str(exc))
