"""把贴在 #228 的两份队名大单（评论 8139036033 第六版、8153083880 第三版）拆成数据文件，写进一份仓库副本，只供在库的副本上试装。
不联网，不碰数据分支。用法：
    python3 -I trial_install2.py <第一份.md> <第二份.md> <仓库副本> <数据分支检出目录（含 state/teams.jsonl、matches.jsonl）> 改名|第一份|两份
  改名：56 家英文名换中文；第一份：再装第一份的二到六节，和英冠／法乙／巴甲的类别、女王巡游的例外；
  两份：再装第二份（241 个国内赛事的类别改成批准、326 条编号、五个国名、蒙特利尔）。每一档都从没装过的副本装起。
审批字段一律写「试装」用的占位值，不是批准。第一份的七节（14 场的队名）不动预测，这里不装；八节 12-28 已经装上了。
最后把每一类的条数打出来，和两份名单里写的对。"""
import collections, hashlib, json, pathlib, re, sys

one, two = (open(p, encoding="utf-8").read().replace("\r", "") for p in sys.argv[1:3])
repo, data, what = pathlib.Path(sys.argv[3]), pathlib.Path(sys.argv[4]), sys.argv[5]
assert what in ("改名", "第一份", "两份")
PR = "https://github.com/qw5563680/FOOTBALL/pull/9999"
OK = {"status": "approved", "approved_by": "qw5563680", "approved_utc": "2026-12-31T00:00:00Z", "approval_pr": PR}
WHY = [{"kind": "owner_reviewed_same_provider_id", "note": "试装"}]
count = collections.OrderedDict()
read = lambda p: json.loads((repo / p).read_text(encoding="utf-8"))
state = lambda n: (json.loads(x) for x in (data / "state" / n).open(encoding="utf-8"))
tally = lambda k, n=1: count.__setitem__(k, count.get(k, 0) + n)


def write(p, doc):
    (repo / p).parent.mkdir(parents=True, exist_ok=True)
    (repo / p).write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def section(text, title):
    return re.search(r"^## %s.*?(?=^## |\Z)" % re.escape(title), text, re.M | re.S).group()


def table(body):
    lines = [x for x in body.split("\n") if x.startswith("| ") and not x.startswith(("| 编号", "| 联赛", "| 赛事"))]
    return [[c.strip() for c in x.strip().strip("|").split(" | ")] for x in lines]


# 一、改名：football-data 的对照条目；接口条目、裁定表里写着旧名字的，跟着换
names, fd = {}, read("data/team_aliases/football_data_co_uk.json")
for leagues, english, chinese, *_ in table(section(one, "一、")):
    names[english] = chinese
    for league in leagues.split("、"):
        old = fd.setdefault(league, {}).get(english)
        assert old is None or old.get("status") == "proposed", (league, english, old)
        fd[league][english] = {"canonical": chinese, "evidence_note": "试装", **OK}
        tally("football-data 条目")
write("data/team_aliases/football_data_co_uk.json", fd)
apif = read("data/team_aliases/api_football.json")
known = {}
for league, entries in apif.items():
    for number, entry in entries.items() if isinstance(entries, dict) else ():
        if isinstance(entry, dict) and entry.get("canonical"):
            if entry["canonical"] in names:
                entry["canonical"] = names[entry["canonical"]]
                tally("接口条目跟着换名")
            if entry.get("status") != "proposed":
                known.setdefault(number, entry)


def swap(node):
    if isinstance(node, dict):
        return {k: swap(v) for k, v in node.items()}
    if isinstance(node, list):
        return [swap(v) for v in node]
    if isinstance(node, str) and node in names:
        tally("裁定表里的名字")
        return names[node]
    return node


write("data/model/league_adjustments.json", swap(read("data/model/league_adjustments.json")))


def add(league, number, english, chinese, kind="接口条目"):
    before = apif.setdefault(league, {}).get(number)
    assert before is None or before.get("status") == "proposed", (league, number, before)
    apif[league][number] = {"binding_scope": {"category": category[league][1], "leagues": [league]}, "canonical": chinese, "evidence": WHY, "name": english, **OK}
    known.setdefault(number, apif[league][number])
    tally(kind)


if what != "改名":
    cats = read("data/identity_categories.json")
    for code, league in (("40", "英冠"), ("62", "法乙"), ("71", "巴甲")):
        assert code not in cats["competitions"], code
        cats["competitions"][code] = dict(cats["competitions"]["39"], league=league)
    if what == "两份":
        for code, row in cats["competitions"].items():
            if re.search(r"(?<!\d)%s＝" % code, section(two, "一、")):
                assert row["status"] == "proposed" and row["category"] == "club/men/senior/first", (code, row)
        batch = json.loads((repo / "data/league_map.json").read_text(encoding="utf-8"))["providers"]["apif"]
        domestic = [c for c, x in batch.items() if isinstance(x, dict) and x.get("history_only")]
        for code in domestic:
            row = cats["competitions"][code]
            assert row["status"] == "proposed", (code, row)
            row.update({k: v for k, v in cats["competitions"]["39"].items() if k != "league"})
        tally("赛事类别改成批准", len(domestic))
    write("data/identity_categories.json", cats)
    proof = repo / "data/identity_reviews/evidence/trial.json"
    proof.write_text("{}", encoding="utf-8")
    odd = read("data/identity_reviews/t68-team-categories.json")
    old = odd["exceptions"][0]
    seen = [{"path": "evidence/trial.json", "sha256": hashlib.sha256(b"{}").hexdigest(), "observed_utc": old["evidence"][0]["observed_utc"]}]
    odd["exceptions"].append(dict(old, competition_id="40", official_team_id="55", provider_team_id="72", allowed_labels=["女王巡游"], evidence=seen))
    write("data/identity_reviews/t68-team-categories.json", odd)
    category = {v["league"]: (k, v["category"]) for k, v in cats["competitions"].items()}

    # 二、三：建队。写在最前面的赛事是它的家；标＊的赛事另外各写一条
    first = []
    for title in ("二、", "三、"):
        for number, english, chinese, where, *_ in table(section(one, title)):
            cells = [re.fullmatch(r"(＊?)(.+?) \d+", x) for x in where.split("、")]
            home = cells[0][2]
            for i, cell in enumerate(cells):
                if i == 0 or cell[1]:
                    add(cell[2], number, english, chinese)
            code, kind = category[home]
            first.append({"action": "create_first_team", "provider": "apif", "provider_team_id": number, "competition_id": code, "category": kind, "canonical": chinese, "evidence": WHY, "review_url": PR + "#issuecomment-1", **OK})
    write("data/identity_reviews/t237-first-team-approvals.json", {"version": 1, "decisions": first})
    tally("建队", len(first))

    # 五：甲是一串文字，乙是表，后面还有 football-data.org 九条、先登记七条
    body = section(one, "五、")
    LONG = {"世俱杯": "俱世界杯", "洲际杯": "国际足联洲际杯"}
    spelled = dict(re.findall(r" (\d+)〔(.*?)〕", two))  # 只在世俱杯这类赛事里有名字的几支，接口的写法从第二份里取
    part = body[body.index("**甲、"):body.index("**乙、")]
    for number, chinese, where in re.findall(r"(\d+) ([^（；]+)（([^）]+)）(?=[；。])", part[part.index("\n"):]):
        for x in where.split("、"):
            before = known.get(number) or {"canonical": chinese, "name": spelled[number]}
            assert before["canonical"] == chinese, (number, chinese, before)
            add(LONG[x.split(" ")[0]], number, before["name"], chinese)
    for number, english, chinese, where in table(body[body.index("**乙、"):]):
        for piece in re.split(r"；(?=[^；：]+ (?:\d+|—)(?:、[^；：]+ (?:\d+|—))*：)", where):
            for x in piece.split("：", 1)[0].split("、"):
                add(re.fullmatch(r"(.+?) (?:\d+|—)", x)[1], number, english, chinese)
    for league, number, chinese in re.findall(r"([^、：]+?) (\d+)＝([^、。]+)", re.search(r"^\*\*先登记的 \d+ 条\*\*.*编号先登记上：(.*)$", body, re.M)[1]):
        add(league, number, known[number]["name"], chinese)
    org = read("data/team_aliases/football_data_org.json")
    for number, english, chinese in re.findall(r"(\d+) ([^＝、：]+)＝([^、。]+)", re.search(r"^\*\*football-data\.org.*$", body, re.M).group()):
        assert number not in org.setdefault("欧冠", {}), number
        org["欧冠"][number] = {"name": english, "canonical": chinese, "evidence": WHY, **OK}
        tally("football-data.org 条目")
    write("data/team_aliases/football_data_org.json", org)

    # 四：国家队，编号管它踢过的、模型要学的那几项赛事
    training = {x["league"] for x in read("data/model/national_team_training.json")["competitions"].values()}
    row = {r[1][10:]: r[0] for r in state("teams.jsonl") if r[1].startswith("apif:team:")}
    played = collections.defaultdict(set)
    for m in state("matches.jsonl"):
        for team in m[3:5]:
            played[team].add(m[2])
    nations = read("data/api_football/nations_senior_approvals.json")
    for number, english, chinese, short, *_ in table(section(one, "四、")):
        entry = {"provider_team_id": number, "name": english, "canonical": chinese, **OK, "binding_scope": {"category": "national/men/senior/standard", "leagues": sorted(played[row[number]] & training)}, "evidence": [{"kind": "national_provider_identity", "provider_team_id": number, "provider_name": english, "path": "state/audit/apif_unmatched_teams.csv", "data_commit": "0" * 40}]}
        if short != "—":
            entry["other_jc_names"] = short.split("、")
        nations["senior_approvals"].append(entry)
        tally("国家队")
    write("data/api_football/nations_senior_approvals.json", nations)
    lottery = read("data/team_aliases/sporttery.json")
    for league, label, chinese, *_ in table(section(one, "六、")):
        lottery.setdefault(league, {})[label] = {"canonical": chinese, "scope": "competition", "evidence": WHY, "approval_source": "试装", **OK}
        tally("竞彩简称")
    write("data/team_aliases/sporttery.json", lottery)

if what == "两份":
    for line in section(two, "一、").split("\n"):
        for chinese, number, english, codes in re.findall(r"＊?([^；]+?) (\d+)〔(.*?)〕([\d、]+)(?=；|$)", line[2:]) if line.startswith("- ") else ():
            for code in codes.split("、"):
                add(cats["competitions"][code]["league"], number, english, chinese, "第二份的条目")
    add("中北美冠", "1614", known["1614"]["name"], known["1614"]["canonical"], "蒙特利尔")
    lands = read("data/football_confederations.json")
    for where, land in (("UEFA", "Ireland"), ("UEFA", "Macedonia"), ("CONCACAF", "Trinidad-And-Tobago"), ("CONCACAF", "Antigua-And-Barbuda"), ("AFC", "Chinese-Taipei")):
        assert land not in lands["confederations"][where]["countries"], land
        lands["confederations"][where]["countries"].append(land)
        tally("国名")
    write("data/football_confederations.json", lands)
write("data/team_aliases/api_football.json", apif)
print(what, "：", "；".join("%s %d" % x for x in count.items()))
