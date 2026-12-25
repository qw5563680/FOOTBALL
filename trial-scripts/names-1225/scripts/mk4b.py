"""队名这一批后加的 4 条批准条目草稿（核对窗口试并 107 条以后新冒出来的「要人看」4 组）。事实取 facts4.json。只写文件。
用法：mk4b.py <facts4.json> <4 行 csv> <feed_manifest.json> <数据提交号> <试并批号> <out.json>"""
import hashlib
import json
import sys

fp, revp, fm, commit, trial, outp = sys.argv[1:7]
facts = json.load(open(fp, encoding="utf-8"))
lines = open(revp, encoding="utf-8").read().splitlines()
header, body = lines[0], lines[1:]
manifest = hashlib.sha256(open(fm, "rb").read()).hexdigest()
assert len(facts) == len(body) == 4
out = {}
for x, line in zip(facts, body):
    lg, pid = x["league"], x["pid"]
    assert line.split(",")[1:3] == [pid, lg], line
    assert x["canonical"] == x["csv_canonical"] and x["count"] == x["csv_count"] and x["example_in_group"], (lg, pid)
    assert not x["other_canonical"] and not x["here"] and not x["near"], (lg, pid)
    assert len(x["elsewhere"]) == 1 and x["elsewhere"][0][2] == "本批草稿（还没生效）", x["elsewhere"]
    assert x["statuses"] == {"finished": x["count"]}, x["statuses"]
    el, _, _, nm, src, wit = x["elsewhere"][0]
    assert nm == x["english"], (nm, x["english"])
    ne = x["n_elsewhere"][el]
    ev = dict(
        kind="owner_reviewed_same_provider_id",
        data_commit=commit,
        archive_manifest_sha256=manifest,
        review_list=dict(
            source="核对窗口整批试并时出的认队清单（本批另外 107 条当作已批装上以后才冒出来；试并批号 " + trial + "）。数据分支上现在的 state/audit/apif_identity_review.csv 里还没有这一行",
            header=header,
            row=line,
            section=x["row"]["section"],
            reason=x["row"]["reason"],
            count=x["csv_count"],
        ),
        project_team_id=str(x["proj"]),
        provisional_team_row_id=str(x["prov"]),
        matches_in_league=x["count"],
        first_kickoff=x["first"],
        last_kickoff=x["last"],
        bound_elsewhere=[dict(league=el, status="proposed（本批草稿 " + src + "，靠同场见证 " + str(wit) + " 场）", name=nm, matches_formal_team=ne["formal"], matches_provisional=ne["provisional"])],
        same_match_recorded_twice=[dict(hours=h, matches=[a, b], league=la, kickoff_utc=k) for h, a, la, b, lb, k in x["same_match_twice"]],
        provisional_left_in_other_leagues=x["provisional_other_leagues"],
        same_provider_id_in_these_four=x["siblings"],
    )
    note = ("同一个接口队号 " + pid + " 在「" + el + "」的对照在本批草稿里（" + src + "，靠同场见证），是同一支正式球队（" + x["canonical"] + "）；接口在本赛事给的英文名是 "
            + x["english"] + "，和那边一样。这一条要和那一条一起批才成立。程序自己不认的原因：" + x["row"]["reason"] + "。"
            + "并进来以后，这支队的比赛之间没有隔 3 到 48 小时的"
            + ("；开球同一时刻的有 " + str(len(x["same_match_twice"])) + " 对，都是同一场比赛两个来源各记了一份，写在 same_match_recorded_twice" if x["same_match_twice"] else "")
            + "。" + ("同一个队号在「" + "」「".join(x["siblings"]) + "」的那一条也在后加的这 4 条里，查隔多久的时候算在一起了。" if x["siblings"] else "")
            + ("这个队号在别的赛事还挂着临时身份的（不在本批）：" + "、".join(k + " " + str(v) + " 场" for k, v in sorted(x["provisional_other_leagues"].items())) + "。" if x["provisional_other_leagues"] else ""))
    ev["note"] = note
    assert pid not in out.get(lg, {})
    out.setdefault(lg, {})[pid] = dict(binding_scope={"category": "club/men/senior/first", "leagues": [lg]}, canonical=x["canonical"], evidence=[ev], name=x["english"], status="proposed")
text = json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
open(outp, "w", encoding="utf-8").write(text)
print("4 条 字节", len(text.encode()), "sha256", hashlib.sha256(text.encode()).hexdigest())
print({lg: sorted(v) for lg, v in out.items()})
for lg, v in out.items():
    for pid, e in v.items():
        print(lg, pid, e["canonical"], e["name"], "｜", e["evidence"][0]["note"])
