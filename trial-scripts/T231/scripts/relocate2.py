"""任务单点到的程序行，在新主干上挪到了第几行：拿旧主干那几行原文到新主干里找一模一样的一段。
用法 relocate2.py <旧根> <新根> <文件:起:止>...。只读两边的文件。"""
import sys

old_root, new_root = sys.argv[1:3]
for ref in sys.argv[3:]:
    path, a, b = ref.rsplit(":", 2)
    a, b = int(a), int(b)
    old = open(f"{old_root}/{path}", encoding="utf-8").read().split("\n")
    new = open(f"{new_root}/{path}", encoding="utf-8").read().split("\n")
    block = old[a - 1:b]
    hits = [i + 1 for i in range(len(new) - len(block) + 1) if new[i:i + len(block)] == block]
    where = "、".join(f"{h}–{h + len(block) - 1}" if len(block) > 1 else str(h) for h in hits) or "找不到一模一样的一段"
    print(f"{path} {a}–{b} → {where} | {block[0].strip()[:70]}")
