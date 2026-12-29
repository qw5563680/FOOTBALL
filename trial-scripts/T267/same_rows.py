"""多存往后 4～12 天的赛程以后：学习用的历史行、出预测用的那几场，读出来是不是一行不差。
用法：same_rows.py <仓库> <当天的数据提交> <后来的数据提交>（在带 src 的干净副本里跑，断网；没有技术数据）"""
import json, subprocess, sys
from pathlib import Path
import pandas as pd
from sqlalchemy.orm import Session
sys.path.insert(0, str(Path(__file__).parent))
from mini2 import build
from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LEGACY_METRIC_PROFILE
repo, sha, later = sys.argv[1:]
at = utc(subprocess.run(["git", "-C", repo, "show", "-s", "--format=%cI", sha], capture_output=True, text=True).stdout.strip()); last = at.normalize() + pd.Timedelta(days=13)
def blob(commit, name):
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{commit}:state/{name}.jsonl"], stdout=subprocess.PIPE)
    return [json.loads(x) for x in p.stdout]
engine = build(repo, sha)
with Session(engine) as session: before = HistoryCorpus(session)
have = set(before._fixtures); teams = {r[0] for r in blob(sha, "teams")}
more = [r for r in blob(later, "matches") if r[1] == "fdorg" and r[0] not in have and at < utc(r[5]) < last and {r[3], r[4]} <= teams]
raw = engine.raw_connection().driver_connection; raw.execute("PRAGMA foreign_keys=OFF")
raw.executemany("INSERT INTO matches (match_id,source,league,home_team_id,away_team_id,kickoff_utc,jc_num,status,counterpart_id) VALUES (?,?,?,?,?,?,NULL,'scheduled',?)", [(*r[:6], r[10] if r[10] in have else None) for r in more])
new = {r[0] for r in more}; links = [r for r in blob(later, "result_source_links") if any(x in new for x in r if isinstance(x, str)) and all(x in have or x in new for x in r[:2])]
cols = [c[1] for c in raw.execute("PRAGMA table_info(result_source_links)")]
raw.executemany(f"INSERT INTO result_source_links ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [[json.dumps(v) if isinstance(v, (dict, list)) else v for v in list(r) + [None] * (len(cols) - len(r))] for r in links]); raw.commit()
with Session(engine) as session: after = HistoryCorpus(session)
print(sha[:8], at, "多存", len(more), "场，其中连着竞彩的登记", len(links), "条；库里比赛", len(before._fixtures), "→", len(after._fixtures))
sold = [k for k, r in before._fixtures.items() if r["source"] == "jc" and at < r["kickoff_utc"] <= at + pd.Timedelta(hours=72)]
for name, profile in (("正式", LEGACY_METRIC_PROFILE), ("新模型", FULL_METRIC_PROFILE)):
    a, b = (c.view(at, metric_profile=profile, extended_technical=profile == FULL_METRIC_PROFILE) for c in (before, after))
    x, y = (c.targets(at, [c.fixture(k) for k in sold], history=h, metric_profile=profile) for c, h in ((before, a), (after, b)))
    same = lambda p, q: len(p) == len(q) and all(repr(sorted(m.items(), key=lambda kv: kv[0])) == repr(sorted(n.items(), key=lambda kv: kv[0])) for m, n in zip(p, q))
    print(name, "历史行", len(a), len(b), "一样" if same(a, b) else "不一样", "| 要预测的", len(x), "场", "一样" if same(x, y) else "不一样")
