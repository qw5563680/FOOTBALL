"""第 3 件：49 组（manual 44＋collision 5）的批准条目草稿。事实取 facts49.json、clash5.json（都是当前数据上重数的）。只写文件。
用法：mk49.py <facts49.json> <clash5.json> <认队清单 csv> <feed_manifest.json> <数据提交号> <公开资料文件> <out.json>"""
import hashlib
import json
import sys

fp, cp, revp, fm, commit, pubp, outp = sys.argv[1:8]
facts = json.load(open(fp, encoding="utf-8"))
clash = json.load(open(cp, encoding="utf-8"))
rev_sha = hashlib.sha256(open(revp, "rb").read()).hexdigest()
manifest = hashlib.sha256(open(fm, "rb").read()).hexdigest()
pub_sha = hashlib.sha256(open(pubp, "rb").read()).hexdigest()
LIV = dict(url="https://en.wikipedia.org/wiki/2019–20_Liverpool_F.C._season", fetched_utc="2026-12-25T11:28Z", raw_sha256=pub_sha,
           says="2019–20 联赛杯八强输给阿斯顿维拉，派的是一套很缺经验的阵容，由 U23 主教练带队；一线队当时在卡塔尔踢 2019 世俱杯。联赛杯最后一场 2019-12-17，世俱杯第一场 2019-12-18")
REVIEW = {
    "英甲/1335": "两场都踢完了，是元旦连赛：英甲 2011-12-30、12-31 一共踢了 12 场，2012-01-02 又是整轮 12 场（库里数的）。不是两支队记在一个编号下。",
    "英甲/58": "两场都踢完了，是圣诞连赛：英甲 2015-12-26 踢了 7 场，12-28 整轮 12 场（库里数的）。不是两支队记在一个编号下。",
    "英甲/55": "两场是对同一个对手、主客对调：常规赛 2013-04-27 整轮 12 场以后就结束了，05-03 到 05-19 英甲一共只有 5 场（库里数的），是附加赛两回合。不是两支队记在一个编号下。",
    "瑞典超甲/2170": "2020-10-16 瑞典超甲主场，10-18 瑞典杯客场，隔 42 小时，是联赛接杯赛的真赛程（12-22 查过：这个对手 2020-08-26 踢过瑞典杯第一轮，盖斯 2021 年 2、3 月接着踢了瑞典杯小组赛，是它自己晋级的）。那场瑞典杯还挂在临时身份上（杯赛等轮次），不归这一条。",
    "日乙/299": "2022-05-21 日乙主场，05-22 日天皇杯第一轮客场（apif:861751），隔 23 小时。接口原件里，05-22 那场挂在 299 名下的队 2-3 输给 Fukuyama City、被淘汰；同一赛季 06-01 第二轮 299 又主场 2-1 赢了同一个对手——第一轮输了的队不可能进第二轮，所以 05-22 那一场不是德岛漩涡，是接口把另一支队记在了 299 名下。第一轮两天 24 场里带日乙球队的只有这 1 场，日乙球队第二轮才进。日乙这一组算；apif:861751 另进排除清单（草稿 exclusion_toku.json，原件路径和哈希在里面）。",
}
out = {}
n = dict(manual=0, collision=0)
for x in facts:
    lg, pid = x["league"], x["pid"]
    key = lg + "/" + pid
    grp_pairs = []
    for h, a, la, ka, b, lb, kb in x["near"]:
        if lg in (la, lb) and (a.startswith("apif:") or b.startswith("apif:")):
            grp_pairs.append(dict(hours=h, matches=[dict(match_id=a, league=la, kickoff_utc=ka), dict(match_id=b, league=lb, kickoff_utc=kb)]))
    grp_pairs = [p for p in grp_pairs if any(m["league"] == lg for m in p["matches"])]
    ev = dict(kind="owner_reviewed_same_provider_id", data_commit=commit, archive_manifest_sha256=manifest,
              review_list=dict(path="state/audit/apif_identity_review.csv", sha256=rev_sha, section=x["section"], reason=x["reason"], count=x["csv_count"]),
              project_team_id=str(x["proj"]), provisional_team_row_id=str(x["prov"]), matches_in_league=x["count"], first_kickoff=x["first"], last_kickoff=x["last"],
              bound_elsewhere=[dict(league=l, status=s, name=nm, matches=x["n_elsewhere"][l]) for l, s, nm in x["elsewhere"]])
    names = sorted({nm for _, _, nm in x["elsewhere"] if nm} | {x["english"]})
    note = ("同一个接口队号 " + pid + " 在别的赛事已有生效对照，是同一支正式球队（" + x["canonical"] + "）；接口在本赛事给的英文名是 " + x["english"]
            + ("，和那边一样" if len(names) == 1 else "，那边写的是 " + "、".join(nm for nm in names if nm != x["english"])) + "。程序自己不认的原因：" + x["reason"] + "。")
    if x["section"] == "manual":
        n["manual"] += 1
        if key == "俱世界杯/40":
            assert len(grp_pairs) == 1 and grp_pairs[0]["hours"] == 21.75, grp_pairs
            ev["near_pairs_reviewed"] = [dict(grp_pairs[0], review="头一场是英联赛杯（不在本条管的赛事里），那一场利物浦派的是青年队，一线队在卡塔尔踢世俱杯；世俱杯这 2 场是一线队，本条照样算。问题在那场联赛杯，另记（任务表第 3 件「同类还有」第 2 条）。", public_source=LIV)]
            note += "并进来以后隔不到 48 小时的只有 1 对，逐对写明在 near_pairs_reviewed。"
        else:
            assert not grp_pairs, (key, grp_pairs)
            note += "并进来以后，本赛事的比赛和这支队已有的比赛之间，没有隔 3 到 48 小时的。"
        evs = [ev]
    else:
        n["collision"] += 1
        c = clash[key]
        note += "清单里「最近的一对」隔 " + str(round(c["hours"], 2)) + " 小时，人看过，写在 clash_reviewed。"
        evs = [ev, dict(kind="clash_reviewed", rule="T209 第 2 条「撞车」：认成同一支以后有两场开球相差不到 48 小时；程序不自己认，交给人看",
                        hours=round(c["hours"], 2), pair=c["pair"], review=REVIEW[key])]
    ev["note"] = note
    assert pid not in out.get(lg, {})
    out.setdefault(lg, {})[pid] = dict(binding_scope={"category": "club/men/senior/first", "leagues": [lg]}, canonical=x["canonical"], evidence=evs, name=x["english"], status="proposed")
assert n == dict(manual=44, collision=5), n
text = json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
open(outp, "w", encoding="utf-8").write(text)
print("49 条 字节", len(text.encode()), "sha256", hashlib.sha256(text.encode()).hexdigest(), "；清单 sha", rev_sha[:16])
print({lg: len(v) for lg, v in out.items()})
diff = [(lg, pid, e["name"], [b["name"] for b in e["evidence"][0]["bound_elsewhere"]]) for lg, v in out.items() for pid, e in v.items() if any(b["name"] != e["name"] for b in e["evidence"][0]["bound_elsewhere"])]
print("英文名和别处写法不一样的", len(diff))
for d in diff:
    print("  ", d)
