# 哪些命令入口（有 main、带数据目录参数）会走到赛季表（直接或隔着别的模块 import 到 stats_scope）。
# 只读源码，不 import 项目代码。用法：entry_points.py <程序根目录>
import ast
import sys
from pathlib import Path

root = Path(sys.argv[1]) / "src"
mods = {}
for path in sorted((root / "zucai").rglob("*.py")):
    name = ".".join(path.relative_to(root).with_suffix("").parts)
    if name.endswith(".__init__"):
        name = name[: -len(".__init__")]
    mods[name] = path


def imports(name, path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()
    pkg = name if path.name == "__init__.py" else name.rpartition(".")[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = pkg.split(".")
                base = ".".join(parts[: len(parts) - node.level + 1] + ([base] if base else []))
            out.add(base)
            out.update(f"{base}.{a.name}" for a in node.names)
    return {m for m in out if m in mods}


graph = {name: imports(name, path) for name, path in mods.items()}
TARGET = "zucai.stats_scope"


def path_to(start):
    seen, stack = {start: None}, [start]
    while stack:
        cur = stack.pop()
        if cur == TARGET:
            chain = []
            while cur is not None:
                chain.append(cur)
                cur = seen[cur]
            return chain[::-1]
        for nxt in sorted(graph[cur]):
            if nxt not in seen:
                seen[nxt] = cur
                stack.append(nxt)
    return None


rows = []
for name, path in mods.items():
    text = path.read_text(encoding="utf-8")
    if "def main(" not in text or "__main__" not in text:
        continue
    has_archive = "--archive" in text or '"archive"' in text or "--database" in text or "--db" in text
    chain = path_to(name)
    rows.append((name, has_archive, chain))
hit = [r for r in rows if r[2]]
print("有 main 的命令入口一共", len(rows), "个；能走到 stats_scope 的", len(hit), "个：")
for name, has_archive, chain in sorted(hit):
    print("  ", name.replace("zucai.", ""), "｜带数据目录或库参数：", "是" if has_archive else "否", "｜经过：", " → ".join(c.replace("zucai.", "") for c in chain[1:4]))
print("走不到的：", sorted(r[0].replace("zucai.", "") for r in rows if not r[2]))
