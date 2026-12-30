"""用法：try_new.py <库> <截点> <出口.json> <竞彩比赛号,…>：同一份库、同一个截点，新队不认／认，各算一遍正式模型的底（不带伤停）。
只看动多少，不看准不准。"""
import json, sys, time
from types import SimpleNamespace
from zucai.predict.base import utc
from zucai.predict.goal_pricing import daily
from zucai.predict.goal_pricing.history import load_corpus
db, at, out, ids = sys.argv[1], utc(sys.argv[2]), sys.argv[3], sys.argv[4].split(",")
parameters, _ = daily._load_parameters(daily.DEFAULT_PARAMS)
batch = dict(batch_id="x", as_of_utc=at.isoformat(), predictions=[dict(match_id=i) for i in ids])
result = {}
for on in (False, True):
    t = time.time(); corpus = load_corpus(db, new_teams=on); read = time.time() - t
    if on:
        for x in corpus.new_teams.values():
            if x.reason is None: print("认了", x.team_id, x.name, x.league, x.provider, x.number, x.borrowed_id, x.confirmed, [(w.match_id, w.provider_match_id) for w in x.witnesses])
    history, counts, model, *_ = daily._cutoff_model(corpus, at, parameters, {}, SimpleNamespace(manifest_sha256="0" * 64), with_absences=False)
    rows, _ = daily._prediction_rows(corpus, batch, at, history, counts, model)
    result["认" if on else "不认"] = rows
    print("认" if on else "不认", "读", round(read, 1), "全程", round(time.time() - t, 1), "秒，训练", len(history), "场")
json.dump(result, open(out, "w", encoding="utf-8"), ensure_ascii=False, default=str)
for a, b in zip(result["不认"], result["认"]):
    if a["status"] != "predicted": print(a["match_id"], a["home"], a["away"], a["reason_code"], b["reason_code"]); continue
    p, q = a["probabilities"]["had"], b["probabilities"]["had"]; worst = max(abs(p[k] - q[k]) for k in "hda") * 100
    print(a["match_id"], a["league"], a["home"], a["away"], "老比赛", a["training_matches"], "→", b["training_matches"], "| 胜平负", [round(p[k] * 100, 1) for k in "hda"], "→", [round(q[k] * 100, 1) for k in "hda"], "最多动", round(worst, 2), "个点", b.get("new_team") and [e["borrowed_team_id"] for e in b["new_team"]])
