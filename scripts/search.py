"""Search the author's bundled reference material without external dependencies."""
import argparse
import json
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KINDS = ("实测", "地图", "触发", "配套", "群问题", "节点", "KKAPI", "JASS", "资料", "旧文档")


def add_editor_nodes(db):
    """Combine the bundled editor definitions and the read-only historical library."""
    catalog = json.loads((ROOT / "references" / "kkwe-2.0.17-nodes.json").read_text("utf-8"))
    records = []
    categories = {"TC_KKAPI": "[KKWE]", "TC_KKPRE": "[KKPRE]"}
    for index, node in enumerate(catalog["nodes"], 1):
        section, name = node["key"].split("/", 1)
        category = categories[node["category"]]
        kind = {"event": "事件", "condition": "条件", "action": "动作", "call": "取值"}[section]
        title = f"{node['title']} · {name} ({kind})"
        scope = f"KKWE {catalog['editor_version']} {category}"
        lines = [node["key"], "分类 " + category, node["description"], node["comment"]]
        for number, param in enumerate(node["params"], 1):
            parts = [f"参数 {number}  {param['type']}"]
            if param["default_value"] != "":
                parts.append(f"默认 {param['default_value']}")
            if "min" in param:
                parts.append(f"最小 {param['min']}")
            if "max" in param:
                parts.append(f"最大 {param['max']}")
            lines.append("，".join(parts))
        if node["return_type"]:
            lines.append("返回类型 " + node["return_type"])
        if node["script_name"]:
            lines.append("脚本名 " + node["script_name"])
        lines.append("本次变化 " + node["change"])
        if node["change"] != "新增":
            lines.append("旧分类 [KKPRE]，当前分类 [KKWE]。")
        if node["change"] == "分类迁移并移除槽位上限":
            lines.append("第 2 个参数保留下限 0，定义里已移除上限 3。游戏实际槽位范围需在目标物品上测试。")
        records.append((-index, "节点", title, scope, "references/kkwe-2.0.17-nodes.json#" + node["key"],
                        "\n".join(line for line in lines if line)))
    db.execute("CREATE TEMP TABLE current_nodes (id INTEGER PRIMARY KEY, kind, title, scope, path, body)")
    templates = json.loads((ROOT / "references/basic-examples.json").read_text("utf-8"))
    for item in templates:
        body = "\n".join([item["tree"], "测试：" + item["test"], item["keywords"], *item["keys"]])
        records.append((item["id"], "模板", item["title"], "基础示例 · 节点定义已核对",
                        "references/basic-examples.json#" + str(item["id"]), body))
    db.executemany("INSERT INTO current_nodes VALUES (?,?,?,?,?,?)", records)
    db.execute("""CREATE TEMP VIEW entries AS
                  SELECT rowid AS rowid, kind, title, scope, path, body FROM main.entries
                  UNION ALL SELECT id, kind, title, scope, path, body FROM current_nodes""")


def search(db, words, kind, limit, match_all=True):
    if kind == "案例":
        filters, params = ["kind NOT IN ('旧文档','模板')"], []
    else:
        filters = ["kind = ?" if kind else "kind != '旧文档'"]
        params = [kind] if kind else []
    matches = ["(instr(lower(title), lower(?)) > 0 OR instr(lower(body), lower(?)) > 0)" for _ in words]
    filters.append("(" + (" AND " if match_all else " OR ").join(matches) + ")")
    for word in words:
        params.extend([word, word])
    title_score = " + ".join("(instr(lower(title), lower(?)) > 0)" for _ in words)
    sql = f"""SELECT rowid, kind, title, scope, path FROM entries
              WHERE {' AND '.join(filters)}
              ORDER BY ({title_score}) DESC, (rowid < 0) DESC,
                  CASE kind WHEN '实测' THEN 0 WHEN '地图' THEN 1 WHEN '触发' THEN 2 ELSE 3 END,
                  length(title), rowid LIMIT ?"""
    return db.execute(sql, [*params, *words, limit]).fetchall()


def main(database=None, kinds=KINDS, before_search=None):
    parser = argparse.ArgumentParser(description="按关键词查 KKWE 作者案例及原文件。多个词以空格分隔。")
    parser.add_argument("words", nargs="*")
    parser.add_argument("--kind", choices=(*kinds, "案例", "模板"), help="可省略；模板查三个基础触发")
    parser.add_argument("--limit", type=int, default=8, choices=range(1, 101), metavar="1–100")
    parser.add_argument("--show", type=int, metavar="ID", help="查看本版索引中指定条目的全文")
    if before_search is not None:
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--current", action="store_true", help="必须确认当前地图，失败时停止")
        mode.add_argument("--editor-url", help="核对指定本机编辑器，失败时停止")
        mode.add_argument("--offline", action="store_true", help="仅查本地资料，跳过编辑器发现")
        parser.add_argument("--update-library", action="store_true", help="主动向 GitHub 请求更新资料")
    args = parser.parse_args()
    words = list(dict.fromkeys(w for arg in args.words for w in arg.split()))
    update = getattr(args, "update_library", False)
    if update and args.offline:
        parser.error("--offline 与 --update-library 不能同时使用")
    if not words and args.show is None and not update:
        parser.error("请给出关键词或 --show ID")
    if before_search is not None and not args.offline and (not update or words or args.show is not None or args.current or args.editor_url):
        before_search(args.editor_url, args.current)
    if database is None:
        path = ROOT / "references" / "library.sqlite3"
    else:
        path = database(update=True) if update else database()
    if update and not words and args.show is None:
        print("当前可用资料库：" + path.name)
        return
    uri = path.as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    try:
        add_editor_nodes(db)
        if args.show is not None:
            row = db.execute("SELECT kind,title,scope,path,body FROM entries WHERE rowid=?", (args.show,)).fetchone()
            if row is None:
                parser.exit(1, "该条目不存在。\n")
            print("\n".join(row))
        else:
            kind = args.kind
            rows = search(db, words, kind, args.limit)
            if not rows and len(words) > 1:
                rows = search(db, words, kind, args.limit, match_all=False)
                if rows:
                    print("无全词匹配，以下是部分关键词结果。")
            for row_id, kind, title, scope, path in rows:
                print(f"[{row_id}] {kind} | {title} | {scope}\n    {path}")
            if not rows:
                print("查询完成，无匹配条目。可按事件、判断、动作拆开查，或核对当前编辑器节点定义。")
    finally:
        db.close()


if __name__ == "__main__":
    main()
