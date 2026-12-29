"""把队名大单里「亚运男足、亚运女足」的条目当成批过（只在内存里），看国家队少年队、女足别的赛事那几组程序怎么判。
用法：sim.py <scratchpad> <仓库> <数据提交> <草稿条目.json> <出口.json>"""
import collections, copy, json, sys
sys.path.insert(0, sys.argv[1] + "/dup")
from pathlib import Path
from mini import build
from zucai.identity_inventory import inventory
from zucai.sources.apif_command import ALIASES
repo, sha, draft, out = sys.argv[2:6]
base = json.loads(Path(ALIASES).read_bytes()); add = json.loads(Path(draft).read_text(encoding="utf-8"))
def put(aliases, league):
    for pid, entry in add[league].items():
        entry = copy.deepcopy(entry); entry.update(status="approved", approved_by="qw5563680", approved_utc="2026-12-29T00:00:00Z", approval_pr="https://github.com/qw5563680/FOOTBALL/pull/1")
        aliases.setdefault(league, {})[pid] = entry
engine = build(repo, sha); raw = engine.raw_connection().driver_connection
NAT = ("亚洲杯23", "奥运男足", "国际友谊赛", "女亚洲杯", "女东亚锦", "奥运女足")
aliases = copy.deepcopy(base)
for league in ("亚运男足", "亚运女足"): put(aliases, league)
clubs = inventory(raw, aliases).clubs
rows = []
for (league, pid), r in sorted(clubs.decisions.items()):
    loc = clubs.geography.by_league("apif", league)
    if not (loc and loc.kind == "national"): continue
    rows.append(dict(league=league, pid=pid, section=r["section"], reason=r["reason"], canonical=r.get("canonical"), games=len(r["matches"]), clash=r.get("clash"),
                     target=r.get("target_category"), drafted=add.get(league, {}).get(pid, {}).get("canonical")))
print("亚运条目", {l: len(add[l]) for l in ("亚运男足", "亚运女足")}, "别的赛事草稿", {l: len(add.get(l, {})) for l in NAT}, sum(len(add.get(l, {})) for l in NAT))
print("国家队赛事里的组", len(rows), collections.Counter((r["league"], r["section"], r["reason"]) for r in rows))
print("程序认的和草稿一样", sum(r["section"] == "automatic" and r["canonical"] == r["drafted"] for r in rows), "不一样", [r for r in rows if r["drafted"] and r["canonical"] != r["drafted"]][:5])
print("草稿没有、程序认了", [(r["league"], r["pid"], r["canonical"]) for r in rows if r["section"] == "automatic" and not r["drafted"]])
missing = [(l, p, add[l][p]["canonical"]) for l in NAT for p in add.get(l, {}) if (l, p) not in {(r["league"], r["pid"]) for r in rows}]
print("草稿有、清单里没有", missing[:10], len(missing))
print("撞车", [(r["league"], r["pid"], r["canonical"], r["clash"]) for r in rows if r["section"] == "collision"])
other = collections.Counter((r["section"], r["reason"]) for (l, p), r in clubs.decisions.items() if not (clubs.geography.by_league("apif", l) and clubs.geography.by_league("apif", l).kind == "national"))
print("俱乐部那边", dict(other))
json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=0, default=str)
