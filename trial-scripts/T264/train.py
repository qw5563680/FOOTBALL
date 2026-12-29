"""训练里同一场算两次的，正式模型和新模型各数一遍。用法：train.py <仓库> <数据提交> <截点> <pairs.json> <出口.json>"""
import collections, json, sys, time
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session
sys.path.insert(0, sys.argv[0].rsplit("/", 1)[0])
from mini import build
from zucai.models import Match
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LEGACY_METRIC_PROFILE
repo, sha, cutoff, pairs, out = sys.argv[1], sys.argv[2], pd.Timestamp(sys.argv[3]), json.load(open(sys.argv[4])), sys.argv[5]
t = time.time(); engine = build(repo, sha); print("小库", round(time.time() - t), "秒", flush=True)
with Session(engine) as session:
    corpus = HistoryCorpus(session)
    cp = dict(session.execute(select(Match.match_id, Match.counterpart_id)).all())
print("读历史", round(time.time() - t), "秒", flush=True)
F = corpus._fixtures; result = {}
like = {frozenset((p["a"], p["b"])) for p in pairs["same"] + pairs["one"] if p["ra"] and p["rb"] and p["ra"][:2] == p["rb"][:2]}
for name, profile in (("正式", LEGACY_METRIC_PROFILE), ("新模型", FULL_METRIC_PROFILE)):
    rows = corpus.view(cutoff, with_schedule=False, metric_profile=profile, extended_technical=profile == FULL_METRIC_PROFILE)
    where = {}
    for i, r in enumerate(rows):
        for m in r["member_ids"]: where[m] = i
    twice = {}
    for i, r in enumerate(rows):
        for m in r["member_ids"]:
            c = cp.get(m)
            if c in where and where[c] != i: twice[frozenset((i, where[c]))] = "互指的一对"
    seen = collections.defaultdict(list)
    for i, r in enumerate(rows): seen[r["home_id"], r["away_id"], r["kickoff_utc"]].append(i)
    for g in seen.values():
        for x in g:
            for y in g:
                if x < y: twice.setdefault(frozenset((x, y)), "同开球同两队")
    for pair in like:
        x, y = sorted(pair)
        if x in where and y in where and where[x] != where[y]: twice.setdefault(frozenset((where[x], where[y])), "像同一场、同比分")
    print(name, "训练", len(rows), "算两次的", len(twice), dict(collections.Counter(twice.values())))
    c = collections.Counter(); show = []
    for pair, why in twice.items():
        x, y = (rows[i] for i in sorted(pair)); c["+".join(sorted((x["league"], y["league"])))] += 1
        show.append((str(x["kickoff_utc"])[:16], x["match_id"], x["league"], x["home"], x["away"], (x["home_goals"], x["away_goals"]), y["match_id"], y["league"], y["home"], y["away"], str(y["kickoff_utc"])[:16], (y["home_goals"], y["away_goals"]), why))
    print("   ", dict(c))
    for s in sorted(show): print("     ", *s)
    result[name] = [list(map(str, s)) for s in sorted(show)]
json.dump(result, open(out, "w", encoding="utf-8"), ensure_ascii=False)
