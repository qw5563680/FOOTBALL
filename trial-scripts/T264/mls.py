import collections, json, sys
import pandas as pd
from sqlalchemy.orm import Session
sys.path.insert(0, sys.argv[0].rsplit("/", 1)[0])
from mini import build
from zucai.predict.goal_pricing.history import HistoryCorpus
engine = build(sys.argv[1], sys.argv[2]); cutoff = pd.Timestamp(sys.argv[3])
with Session(engine) as s: corpus = HistoryCorpus(s)
R = corpus._results; u = set(R.attrs.get("unverified_source_rows", ())); b = set(R.attrs.get("actual_observation_bounded_rows", ()))
have = {r.match_id: r for r in R.itertuples()}
pend = R.attrs.get("pending_fd_identity_overlaps") or []
print("待核对的 fd 重叠", len(pend), pend[:2])
pairs = [p for p in json.load(open(sys.argv[4]))["same"] if p["lga"] == "美职"]
eligible = {r["match_id"] for r in corpus._eligible_results(cutoff).to_dict("records")}
known = {r["match_id"] for r in corpus._known_results(cutoff)}
c = collections.Counter()
for p in pairs:
    a = p["a"] if p["a"].startswith("apif") else p["b"]; f = p["b"] if a == p["a"] else p["a"]
    r = have.get(a)
    c[("身份没核实" if a in u else "身份核实了", "时间按采集" if a in b else "", "可用时间空" if r is not None and pd.isna(r.available_utc) else "有时间" if r is not None else "没这行", "fd 那行在训练" if f in known else "fd 不在", "接口那行在训练" if a in known else "接口不在", "够格" if a in eligible else "不够格")] += 1
print(c)
a = [p["a"] if p["a"].startswith("apif") else p["b"] for p in pairs if (p["a"] if p["a"].startswith("apif") else p["b"]) not in u]
for k in a[:3]:
    if k in have: print(k, have[k])
allx = R[R.league.eq("美职") & R.source.eq("apif")]
print("美职接口行（身份核实的）", len(allx), "可用时间空", int(allx.available_utc.isna().sum()), "在训练", sum(m in known for m in allx.match_id))
print("各来源", R[R.league.eq("美职")].groupby(["source", R.kickoff_utc.dt.year]).size().to_dict())
