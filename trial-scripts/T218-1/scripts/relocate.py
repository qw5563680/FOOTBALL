"""T218-1 单子点到的行：旧主干（18974cf1）那几行，在新主干（653dea56）的第几行。
用法 relocate.py <旧根> <新根>。只读两边的文件。"""
import sys
old_root, new_root = sys.argv[1:3]
S = "src/zucai/"
REFS = [
    (S + "sources/api_football.py", 466, 466), (S + "sources/api_football.py", 483, 483), (S + "sources/api_football.py", 511, 526),
    (S + "stats_direct.py", 45, 52), (S + "stats_direct.py", 153, 153), (S + "stats_direct.py", 245, 255),
    (S + "stats_scope.py", 98, 103), (S + "nations.py", 208, 241), (S + "round_backfill.py", 116, 125),
    (S + "match_rounds.py", 143, 163), (S + "stats_schedule.py", 147, 152), (S + "stats_schedule.py", 170, 171),
    (S + "stats_schedule.py", 535, 535), (S + "stats_schedule.py", 602, 610), (S + "stats_schedule.py", 669, 669),
    (S + "stats_schedule.py", 699, 699), (S + "features/injuries.py", 302, 302), (S + "features/injuries.py", 398, 398),
    (S + "features/injuries.py", 420, 430), (S + "features/injuries.py", 622, 630),
    (S + "predict/goal_pricing/absence_history.py", 193, 193), (S + "db.py", 80, 96), (S + "sources/apif_ingest.py", 804, 811),
    (".github/workflows/football-pregame-lineups.yml", 79, 92), (S + "cloud_feeds.py", 739, 739),
    (S + "identity_gate_evidence.py", 184, 184), (S + "injuries_identity.py", 42, 42), (S + "pregame_schedule.py", 153, 153),
    (S + "stats_link.py", 70, 70), (S + "stats_link.py", 190, 190), (S + "stats_link.py", 267, 267),
    (S + "stats_people_queue.py", 110, 110), (S + "stats_progress.py", 110, 112),
]
cache = {}
def lines(root, path):
    key = (root, path)
    if key not in cache:
        cache[key] = open(f"{root}/{path}", encoding="utf-8").read().split("\n")
    return cache[key]
for path, a, b in REFS:
    old = lines(old_root, path); new = lines(new_root, path)
    block = old[a - 1:b]
    hits = [i + 1 for i in range(len(new) - len(block) + 1) if new[i:i + len(block)] == block]
    name = path.replace(S, "")
    if len(hits) == 1:
        tag = "没动" if hits[0] == a else f"挪到 {hits[0]}–{hits[0] + len(block) - 1}" if b > a else f"挪到 {hits[0]}"
        print(f"{name} {a}–{b}: {tag}")
    else:
        first = [i + 1 for i, l in enumerate(new) if l.strip() == block[0].strip() and l.strip()]
        print(f"{name} {a}–{b}: 整段对不上（{len(hits)} 处）；头一行「{block[0].strip()[:60]}」在新文件 {first[:5]}")
