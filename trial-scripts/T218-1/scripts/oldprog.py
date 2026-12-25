# 旧程序（主干 18974cf1）读到带新文件、新栏目的存档会怎样：用程序自己的检查 archive_info 试
# oldprog.py <root> <arc（只读，不改）> <临时目录>
import json, os, shutil, sys, hashlib
from pathlib import Path
root, arc, tmp = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
sys.path.insert(0, root + "/src")
from zucai import cloud_feeds as cf
base = json.loads((arc / "feed_manifest.json").read_text(encoding="utf-8"))
def attempt(name, change):
    d = tmp / name
    if d.exists(): shutil.rmtree(d)
    d.mkdir(parents=True); meta = json.loads(json.dumps(base))
    keep = {}
    for key in ("state/teams.jsonl", "state/matches.jsonl", "state/results.jsonl", "state/closing_odds.jsonl", "state/match_rounds.jsonl"):
        t = d / key; t.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(arc / key, t); keep[key] = meta["files"][key]
    # 只留最少的几个文件：别的块去掉，免得拖别的检查进来
    meta["files"] = keep
    for k in ("fd_stats_links", "result_source_links", "result_source_identities", "technical_data"): meta.pop(k, None)
    change(meta, d); (d / "feed_manifest.json").write_text(json.dumps(meta), encoding="utf-8")
    try: cf.archive_info(d); print(name, "→ 通过")
    except Exception as e: print(name, "→", type(e).__name__, str(e)[:120])
    shutil.rmtree(d)
def add(key):
    def f(meta, d):
        p = d / key; p.write_text("[]\n"); meta["files"][key] = hashlib.sha256(p.read_bytes()).hexdigest()
    return f
attempt("原样", lambda m, d: None)
attempt("多一个 state/match_shootouts.jsonl", add("state/match_shootouts.jsonl"))
attempt("多一个 state/kickoff_moves.jsonl", add("state/kickoff_moves.jsonl"))
attempt("轮次那一块写成第2版", lambda m, d: m["match_rounds"].update(version=2, columns=m["match_rounds"]["columns"] + ["season"]))
def cols(m, d): m["columns"]["matches"] = list(m["columns"]["matches"]) + ["x"]
attempt("清单里只多一个没见过的块", lambda m, d: m.update(match_shootouts=dict(version=1)))
