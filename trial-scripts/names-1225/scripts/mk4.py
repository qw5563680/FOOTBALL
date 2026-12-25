"""第 28 件再加 4 条：国际足联洲际杯／2281 托卢卡、／2699 马姆洛迪；中北美冠／2281 托卢卡；俱世界杯／2699 马姆洛迪。
见证取数据分支存着的洲际杯 2026 赛季页原件，和库里竞彩那一场逐项比（开球、主队、客队位置、全场、半场）。只读。
用法：mk4.py <matches.jsonl> <teams.jsonl> <results.jsonl> <原件 json> <原件在数据分支的路径> <feed_manifest.json> <数据提交号> <主干 api_football.json> <认队清单 csv> <out.json>"""
import csv
import hashlib
import json
import sys
from datetime import datetime

mp, tp, rp, op, opath, fm, commit, mainp, revp, outp = sys.argv[1:11]
M = {}
for line in open(mp, encoding="utf-8"):
    r = json.loads(line)
    M[r[0]] = r
T = {}
for line in open(tp, encoding="utf-8"):
    r = json.loads(line)
    T[r[0]] = r
RES = {}
for line in open(rp, encoding="utf-8"):
    r = json.loads(line)
    RES[r[0]] = r
raw = open(op, "rb").read()
osha = hashlib.sha256(raw).hexdigest()
page = {str(x["fixture"]["id"]): x for x in json.loads(raw)["response"]}
manifest = hashlib.sha256(open(fm, "rb").read()).hexdigest()
main = json.load(open(mainp, encoding="utf-8"))
review = [r for r in csv.DictReader(open(revp, encoding="utf-8", newline=""))]
rid = {v[1]: k for k, v in T.items()}
ts = lambda s: datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")


def opponent_text(pid, jc_name, league):
    have = sorted((lg, e[pid]["status"]) for lg, e in main.items() if isinstance(e, dict) and pid in e and isinstance(e[pid], dict) and e[pid].get("canonical") == jc_name)
    assert have, (pid, jc_name)
    rows = [r for r in review if r["provider_team_id"] == pid and r["league"] == league]
    assert len(rows) == 1 and rows[0]["section"] == "manual" and rows[0]["canonical"] == jc_name, rows
    return ("已有生效对照（" + "、".join(lg + "／" + pid + " " + st for lg, st in have) + "，都是" + jc_name + "）；本赛事这一条在认队清单「要人看」里（" + rows[0]["reason"] + "），同一批请批")


def witness(fid, jc_id, pid):
    x = page[fid]
    a = M["apif:" + fid]
    j = M[jc_id]
    assert a[5] == j[5] == x["fixture"]["date"][:19] + ".000000Z", (a[5], j[5], x["fixture"]["date"])
    assert x["teams"]["away"]["id"] == int(pid), x["teams"]
    hid = str(x["teams"]["home"]["id"])
    assert T[a[3]][1] == "apif:team:" + hid and T[a[4]][1] == "apif:team:" + pid, (T[a[3]][1], T[a[4]][1])
    ra, rj = RES["apif:" + fid], RES[jc_id]
    ft = [x["score"]["fulltime"]["home"], x["score"]["fulltime"]["away"]]
    ht = [x["score"]["halftime"]["home"], x["score"]["halftime"]["away"]]
    assert ft == [rj[1], rj[2]] == [ra[1], ra[2]], (ft, rj, ra)
    assert ht == [rj[3], rj[4]], (ht, rj)
    same = [y for y in page.values() if y["fixture"]["date"] == x["fixture"]["date"] and [y["score"]["fulltime"]["home"], y["score"]["fulltime"]["away"]] == ft]
    w = dict(apif_away=[int(pid), x["teams"]["away"]["name"]], apif_fixture_id=int(fid), apif_fulltime=ft, apif_halftime=ht, apif_home=[int(hid), x["teams"]["home"]["name"]],
             apif_status=x["fixture"]["status"]["short"], counterpart_id=jc_id, counterpart_score=[rj[1], rj[2]], counterpart_halftime=[rj[3], rj[4]], kickoff_utc=j[5],
             opponent=opponent_text(hid, T[j[3]][1], "国际足联洲际杯"), opponent_jc_name=T[j[3]][1], original=opath, original_sha256=osha, side="away",
             unique_by_kickoff_and_score_in_original=len(same) == 1)
    if x["fixture"]["status"]["short"] == "PEN":
        w["how_settled"] = "这一场 90 分钟 0:0、加时 0:0、点球 " + str(x["score"]["penalty"]["home"]) + ":" + str(x["score"]["penalty"]["away"]) + "；竞彩记的是 90 分钟比分，和接口的常规时间比分一样。"
    return w, j[4], a[4]


def gaps(rows_ids):
    rows = [m for m in M.values() if m[3] in rows_ids or m[4] in rows_ids]
    ks = sorted({ts(m[5]) for m in rows})  # 竞彩那一行和接口那一行是同一场（开球同一分钟），算一场
    d = [(b - a).total_seconds() / 3600 for a, b in zip(ks, ks[1:])]
    return len(rows), len(ks), min(d)


NOTE = ("见证是库里的接口比赛（两队都还挂在临时身份下）和竞彩卖过的同一场：开球同一分钟、主队是同一支（接口队号在别的赛事已有生效对照）、"
        "本队都在客队位置、常规时间比分和半场比分都一样。原件是数据分支存着的洲际杯 2026 赛季页（一共 5 场，每一场的开球时刻和比分在这一份里都只有一场）。")
PLAN = {"2281": ("托卢卡", "Toluca", [("1653412", "jc:2043360")], "中北美冠", 166.0, 12), "2699": ("马姆洛迪", "Mamelodi Sundowns", [("1655914", "jc:2043449"), ("1657014", "jc:2043490")], "俱世界杯", 69.0, 8)}
out = {}
for pid, (cn, en, wits, other, want_gap, want_n) in PLAN.items():
    ws = []
    proj = prov = None
    for fid, jc_id in wits:
        w, p, q = witness(fid, jc_id, pid)
        ws.append(w)
        assert proj in (None, p) and prov in (None, q)
        proj, prov = p, q
    assert T[proj][1] == cn and T[prov][1] == "apif:team:" + pid, (T[proj], T[prov])
    assert all(x["teams"]["away"]["name"] == en for x in (page[f] for f, _ in wits))
    for lg in ("国际足联洲际杯", other):
        assert pid not in main.get(lg, {}), (lg, pid)
    nrows, n, g = gaps({proj, prov})
    assert n == want_n and abs(g - want_gap) < 1e-9, (pid, nrows, n, g)
    gap_note = " 认成同一支以后，这支队一共 " + str(n) + " 场（正式行 " + str(proj) + "、临时行 " + str(prov) + " 合起来 " + str(nrows) + " 行，竞彩和接口的同一场算一场），相邻两场最近隔 " + str(int(g)) + " 小时，没有不到 48 小时的。"
    ev = dict(archive_manifest_sha256=manifest, data_commit=commit, kind="owner_reviewed_fixture", note=NOTE + gap_note, project_team_id=str(proj), provisional_team_row_id=str(prov), witnesses=ws)
    out.setdefault("国际足联洲际杯", {})[pid] = dict(binding_scope={"category": "club/men/senior/first", "leagues": ["国际足联洲际杯"]}, canonical=cn, evidence=[ev], name=en, status="proposed")
    n_other = sum(1 for m in M.values() if m[2] == other and prov in (m[3], m[4]))
    n_jc_other = sum(1 for m in M.values() if m[1] == "jc" and proj in (m[3], m[4]) and m[2] == other)
    ev2 = dict(ev)
    ev2["witness_league"] = "国际足联洲际杯"
    ev2["note"] = (other + "里竞彩没卖过这支队的比赛（竞彩行 " + str(n_jc_other) + " 场），找不到本赛事的见证；这里的见证是同一个接口队号 " + pid + " 在国际足联洲际杯的比赛，照抄本批「国际足联洲际杯／" + pid
                   + "」那一条。接口在" + other + "记在这个队号下的有 " + str(n_other) + " 场。原注：" + ev["note"])
    out.setdefault(other, {})[pid] = dict(binding_scope={"category": "club/men/senior/first", "leagues": [other]}, canonical=cn, evidence=[ev2], name=en, status="proposed")
    print(pid, cn, en, "正式行", proj, "临时行", prov, "合起来", n, "场，最近隔", g, "小时；", other, "接口", n_other, "场、竞彩", n_jc_other, "场；见证", [(w["apif_fixture_id"], w["counterpart_id"], w["apif_fulltime"], w["apif_status"], w["unique_by_kickoff_and_score_in_original"]) for w in ws])
text = json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
open(outp, "w", encoding="utf-8").write(text)
print("4 条 字节", len(text.encode()), "sha256", hashlib.sha256(text.encode()).hexdigest(), "；原件", osha[:16], "存档清单", manifest[:16])
print("对手那一句：", out["国际足联洲际杯"]["2281"]["evidence"][0]["witnesses"][0]["opponent"])
print("对手那一句：", out["国际足联洲际杯"]["2699"]["evidence"][0]["witnesses"][1]["opponent"])
