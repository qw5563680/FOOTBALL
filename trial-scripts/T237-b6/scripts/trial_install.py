"""把贴在 #228 的「队名大单」（评论 8139036033）拆成对照表，写进一份仓库副本，只供在库的副本上试装。不联网，不碰数据分支。
用法：python3 -I trial_install.py <评论原文.md> <仓库副本> <数据分支检出目录（含 state/）> 改名|全部
  改名：只装第一类（56 家英文名换中文）；全部：再装第二到第六类、第八类，和英冠／法乙／巴甲三个赛事的类别。
审批字段一律写成「试装」用的占位值，不是批准。脚本最后把每一类的条数打出来，和评论里写的对。"""
import collections, hashlib, json, pathlib, re, sys

text, repo, data, what = open(sys.argv[1], encoding="utf-8").read(), *map(pathlib.Path, sys.argv[2:4]), sys.argv[4]
assert what in ("改名", "全部")
PR = "https://github.com/qw5563680/FOOTBALL/pull/9999"
OK = {"status": "approved", "approved_by": "qw5563680", "approved_utc": "2026-12-28T00:00:00Z", "approval_pr": PR}
read = lambda p: json.loads((repo / p).read_text(encoding="utf-8"))
lines = lambda n: (json.loads(x) for x in (data / "state" / n).open(encoding="utf-8"))


def write(p, doc):
    (repo / p).parent.mkdir(parents=True, exist_ok=True)
    (repo / p).write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def rows(title):
    """某一节的表：每行去掉头尾的竖线拆开；五那一节把小标题里的赛事放在最前面。"""
    body = re.search(r"^## %s.*?(?=^## |\Z)" % re.escape(title), text, re.M | re.S).group()
    league, out = None, []
    for line in body.split("\n"):
        if m := re.fullmatch(r"\*\*(.+?)\*\*（(\d+)）", line.strip()):
            league = m[1]
        elif line.startswith("| ") and not line.startswith(("| 编号", "| 联赛", "| 赛事")):
            out.append([league, *(c.strip() for c in line.strip().strip("|").split(" | "))])
    return body, out


count = collections.OrderedDict()
# 一、改名：football-data 的对照条目；接口条目和裁定表里写着旧名字的，跟着换
names, fd = {}, read("data/team_aliases/football_data_co_uk.json")
for _, leagues, english, chinese, *_ in rows("一、")[1]:
    names[english] = chinese
    for league in leagues.split("、"):
        old = fd.setdefault(league, {}).get(english)
        assert old is None or old.get("status") == "proposed", (league, english, old)
        fd[league][english] = {"canonical": chinese, "evidence_note": "试装", **OK}
        count["football-data 条目"] = count.get("football-data 条目", 0) + 1
write("data/team_aliases/football_data_co_uk.json", fd)
apif = read("data/team_aliases/api_football.json")
for league, entries in apif.items():
    for entry in entries.values() if isinstance(entries, dict) else ():
        if isinstance(entry, dict) and entry.get("canonical") in names:
            entry["canonical"] = names[entry["canonical"]]
            count["接口条目跟着换名"] = count.get("接口条目跟着换名", 0) + 1


def swap(node):
    if isinstance(node, dict):
        return {k: swap(v) for k, v in node.items()}
    if isinstance(node, list):
        return [swap(v) for v in node]
    if isinstance(node, str) and node in names:
        count["裁定表里的名字"] = count.get("裁定表里的名字", 0) + 1
        return names[node]
    return node


write("data/model/league_adjustments.json", swap(read("data/model/league_adjustments.json")))
if what == "全部":
    cats = read("data/identity_categories.json")
    for code, league in (("40", "英冠"), ("62", "法乙"), ("71", "巴甲")):
        cats["competitions"][code] = dict(cats["competitions"]["39"], league=league)
    write("data/identity_categories.json", cats)
    proof = repo / "data/identity_reviews/evidence/trial.json"
    proof.write_text("{}", encoding="utf-8")
    odd = read("data/identity_reviews/t68-team-categories.json")
    old = odd["exceptions"][0]
    seen = [{"path": "evidence/trial.json", "sha256": hashlib.sha256(b"{}").hexdigest(), "observed_utc": old["evidence"][0]["observed_utc"]}]
    odd["exceptions"].append(dict(old, competition_id="40", official_team_id="55", provider_team_id="72", allowed_labels=["女王巡游"], evidence=seen))
    write("data/identity_reviews/t68-team-categories.json", odd)
    category = {v["league"]: (k, v["category"]) for k, v in cats["competitions"].items()}
    why = [{"kind": "owner_reviewed_same_provider_id", "note": "试装"}]

    def add(league, number, english, chinese):
        before = apif.setdefault(league, {}).get(number)
        assert before is None or before.get("status") == "proposed", (league, number, before)
        apif[league][number] = {"binding_scope": {"category": category[league][1], "leagues": [league]}, "canonical": chinese, "evidence": why, "name": english, **OK}
        count["接口条目"] = count.get("接口条目", 0) + 1

    first = []
    for title in ("二、", "三、"):
        for _, number, english, chinese, where, *_ in rows(title)[1]:
            leagues = [re.fullmatch(r"(.+?) \d+", x)[1] for x in where.split("、")]
            for league in leagues:
                add(league, number, english, chinese)
            code, kind = category[leagues[0]]
            first.append({"action": "create_first_team", "provider": "apif", "provider_team_id": number, "competition_id": code, "category": kind, "canonical": chinese, "evidence": why, "review_url": PR + "#issuecomment-1", **OK})
    write("data/identity_reviews/t237-first-team-approvals.json", {"version": 1, "decisions": first})
    count["建队"] = len(first)
    body, table = rows("五、")
    for league, number, english, chinese, *_ in table:
        add(league, number, english, chinese)
    provider = {x["provider_team_id"]: apif[cats["competitions"][x["competition_id"]]["league"]][x["provider_team_id"]]["name"] for x in first}
    for league, number, chinese in re.findall(r"([^、：]+) (\d+)＝([^、。]+)", re.search(r"^\*\*先登记的 \d+ 条\*\*.*编号先登记上：(.*)$", body, re.M)[1]):
        add(league, number, provider[number], chinese)
    org = read("data/team_aliases/football_data_org.json")
    for number, english, chinese in re.findall(r"(\d+) ([^＝、：]+)＝([^、。]+)", re.search(r"^\*\*football-data\.org.*$", body, re.M).group()):
        org.setdefault("欧冠", {})[number] = {"name": english, "canonical": chinese, "evidence": why, **OK}
        count["football-data.org 条目"] = count.get("football-data.org 条目", 0) + 1
    write("data/team_aliases/football_data_org.json", org)
    training = {x["league"] for x in read("data/model/national_team_training.json")["competitions"].values()}
    row = {r[1][10:]: r[0] for r in lines("teams.jsonl") if r[1].startswith("apif:team:")}
    played = collections.defaultdict(set)
    for m in lines("matches.jsonl"):
        for team in m[3:5]:
            played[team].add(m[2])
    nations = read("data/api_football/nations_senior_approvals.json")
    for _, number, english, chinese, short, *_ in rows("四、")[1]:
        entry = {"provider_team_id": number, "name": english, "canonical": chinese, **OK, "binding_scope": {"category": "national/men/senior/standard", "leagues": sorted(played[row[number]] & training)}, "evidence": [{"kind": "national_provider_identity", "provider_team_id": number, "provider_name": english, "path": "state/audit/apif_unmatched_teams.csv", "data_commit": "0" * 40}]}
        if short != "—":
            entry["other_jc_names"] = short.split("、")
        nations["senior_approvals"].append(entry)
        count["国家队"] = count.get("国家队", 0) + 1
    write("data/api_football/nations_senior_approvals.json", nations)
    lottery = read("data/team_aliases/sporttery.json")
    for _, league, label, chinese, *_ in rows("六、")[1]:
        lottery.setdefault(league, {})[label] = {"canonical": chinese, "scope": "competition", "evidence": why, "approval_source": "试装", **OK}
        count["竞彩简称"] = count.get("竞彩简称", 0) + 1
    write("data/team_aliases/sporttery.json", lottery)
    ONLY = {("葡萄牙杯", "221"): "794065", ("亚冠乙", "2992"): "254183 254200 254225 254236 254257 254277", ("亚冠精英", "2939"): "254035 254036 254043 254044 254058 254075 254092 254115 254129 254146", ("亚冠乙", "211"): "254337 254353 254371 254392 254409 254425 254582 254585", ("亚冠乙", "532"): "254567 254568 254577 254578", ("法国杯", "196"): "526824", ("国际友谊赛", "10177"): "1642997 1643012", ("国际友谊赛", "64"): "1189529", ("国际友谊赛", "1605"): "1583636", ("国际友谊赛", "1612"): "1550834", ("国际友谊赛", "1615"): "1546510", ("国际友谊赛", "1616"): "1583641", ("国际友谊赛", "2523"): "1035601", ("国际友谊赛", "2746"): "1583651", ("国际友谊赛", "4220"): "1514457 1514458", ("日天皇杯", "756"): "413048", ("日天皇杯", "315"): "413035", ("韩国杯", "2756"): "841826", ("亚冠乙", "4217"): "293129 293130 324093 324094", ("日天皇杯", "299"): "861751"}
    held = read("data/api_football/identity_exclusions.json")
    for _, league, number, matches, reason, *_ in rows("八、")[1]:
        ids = ["apif:" + x for x in ONLY.pop((league, number)).split()]
        assert len(ids) == int(matches), (league, number)
        held["exclusions"].append({"league": league, "team_id": number, "match_ids": ids, "reason": reason, "evidence": why, **OK})
        count["排除（条）"] = count.get("排除（条）", 0) + 1
        count["排除（场）"] = count.get("排除（场）", 0) + len(ids)
    assert not ONLY, ONLY
    write("data/api_football/identity_exclusions.json", held)
write("data/team_aliases/api_football.json", apif)
print("；".join("%s %d" % x for x in count.items()))
