"""T223 单子引的每一处（写单时主干 18974cf1）拿到新主干里找。用法：map.py <仓库> <旧> <新>"""
import subprocess, sys
repo, old, new = sys.argv[1:4]
S = "src/zucai/"
C = [  # 单子行, 文件, 起, 止
 (39, S+"sources/apif_stats.py", 314, 318), (39, S+"stats_probe.py", 109, 115),
 (40, S+"stats_storage.py", 556, 569), (40, S+"stats_storage.py", 361, 387), (40, S+"stats_storage.py", 636, 652),
 (41, S+"predict/goal_pricing/history.py", 152, 152), (41, S+"predict/goal_pricing/history.py", 368, 393),
 (54, S+"sources/apif_stats.py", 250, 251), (54, S+"sources/apif_stats.py", 393, 393), (54, S+"stats_batch.py", 683, 686),
 (55, S+"sources/apif_stats.py", 367, 368), (56, S+"stats_probe.py", 100, 107),
 (91, S+"stats_storage.py", 530, 535), (91, S+"stats_storage.py", 570, 573), (91, S+"stats_audit.py", 187, 207),
 (94, S+"stats_audit.py", 30, 30), (95, S+"predict/goal_pricing/t164_players.py", 432, 432),
 (97, S+"predict/goal_pricing/history.py", 285, 285), (98, S+"predict/goal_pricing/history.py", 387, 387),
 (99, S+"predict/goal_pricing/history.py", 397, 397), (99, S+"predict/goal_pricing/history.py", 422, 422),
 (130, S+"stats_schedule.py", 306, 307), (133, "docs/ARCHITECTURE.md", 739, 739), (133, "docs/ARCHITECTURE.md", 760, 761),
 (134, "docs/DATA_SOURCES.md", 1084, 1084), (134, "docs/DATA_SOURCES.md", 1161, 1162),
]
cache = {}
def show(rev, p):
    if (rev, p) not in cache:
        r = subprocess.run(["git", "-C", repo, "show", f"{rev}:{p}"], capture_output=True, text=True)
        cache[(rev, p)] = r.stdout.split("\n") if r.returncode == 0 else None
    return cache[(rev, p)]
for tl, p, a, b in C:
    o, n = show(old, p), show(new, p)
    name = p.replace(S, "")
    if o is None or n is None:
        print(f"{tl}\t{name}\t{a}-{b}\t取不到"); continue
    seg = o[a - 1:b]
    if n[a - 1:b] == seg:
        print(f"{tl}\t{name}\t{a}-{b}\t没变"); continue
    hits = [k + 1 for k in range(len(n) - len(seg) + 1) if n[k:k + len(seg)] == seg]
    if hits:
        print(f"{tl}\t{name}\t{a}-{b}\t挪到 {hits[0]}-{hits[0] + len(seg) - 1}" + (f"（同文 {len(hits)} 处）" if len(hits) > 1 else "")); continue
    # 原文变了：按头、尾两行各找
    h = [k + 1 for k, x in enumerate(n) if x == seg[0] and x.strip()]
    t = [k + 1 for k, x in enumerate(n) if x == seg[-1] and x.strip()]
    print(f"{tl}\t{name}\t{a}-{b}\t原文变了；头行在 {h[:3]}，尾行在 {t[:3]}；旧头行：{seg[0].strip()[:60]}")
