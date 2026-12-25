"""第 28 件：44 支队的条目草稿和给所有者看的清单。用法：mklist.py <checked.json> <数据分支目录> <数据提交号> <条目草稿 json> <清单 md>"""
import collections, hashlib, json, sys
c = json.load(open(sys.argv[1], encoding="utf-8")); arc, commit = sys.argv[2], sys.argv[3]
manifest = hashlib.sha256(open(arc + "/feed_manifest.json", "rb").read()).hexdigest()
CAT = {"亚运男足": "national/men/U23/asian_games", "亚运女足": "national/women/senior/standard"}
ORDER = ["日乙", "英锦标赛", "亚冠精英", "亚冠乙", "巴西杯", "法国杯", "亚运男足", "亚运女足"]
WHY = {"1606731": "同开球同比分的另一场是 Vanraure Hachinohe 对 Montedio Yamagata，库里已经记在「八户南源」「山形山神」名下，是另外两支认得的队",
       "1606750": "同开球同比分的另一场是 Tokushima Vortis 对 Tegevajaro Miyazaki；Tegevajaro Miyazaki 凭自己的见证是「宫崎牛鸟」，不是「富山胜利」",
       "1606711": "同开球同比分的另一场是 Ventforet Kofu 对 Yokohama FC；这两支凭自己的见证是「甲府风林」「横滨」",
       "1588846": "同开球同比分的另一场是 Grimsby 对 Nottingham Forest U21；Grimsby 凭自己的见证是「格里姆」，不是「伯顿」",
       "1588908": "同开球同比分的另一场是 Crewe 对 Aston Villa U21；「米尔顿」在 jc:2042685 里是客队，两场都出现的接口球队只有 Milton Keynes Dons",
       "1588906": "同开球同比分的另一场是 Crawley Town 对 Brentford U21；「米尔顿」在 jc:2041643 里是主队，两场都出现的接口球队只有 Milton Keynes Dons",
       "1630359": "同开球同比分的另一场是 Phnom Penh Crown 对 Kuching FA；上海申花、淡宾尼士各自另有严的见证",
       "1630401": "同开球同比分的另一场是 Kitchee 对 Phnom Penh Crown；上海申花另有严的见证"}
entries = collections.OrderedDict(); rows = collections.defaultdict(list)
for x in sorted(c, key=lambda x: (ORDER.index(x["league"]), int(x["api_team"]))):
    good = [w for w in x["witness"] if w["all_ok"]]; twin = [w for w in x["witness"] if not w["all_ok"]]
    wit = []
    for w in x["witness"]:
        wit.append({"apif_fixture_id": int(w["api"]), "counterpart_id": w["jc"], "kickoff_utc": w["kickoff"], "side": w["side"], "counterpart_score": w["jc_score"], "apif_fulltime": w["api_fulltime"],
                    "apif_status": w["api_status"], "apif_home": w["api_home"], "apif_away": w["api_away"], "opponent_jc_name": w["opponent_jc"],
                    "opponent": {"已有对照": "已有生效对照", "试算名单里": "第 4 件试算名单里（还没生效）", "都没有": "本批新认的"}[w["opponent_kind"]],
                    "unique_by_kickoff_and_score_in_original": w["checks"]["原件里同开球同比分只有这一场"], **({"how_settled": WHY[w["api"]]} if not w["all_ok"] else {}), "original": w["original"], "original_sha256": w["original_sha256"]})
    entries.setdefault(x["league"], collections.OrderedDict())[x["api_team"]] = {
        "name": x["api_name"], "canonical": x["jc_name"], "status": "proposed",
        "binding_scope": {"leagues": [x["league"]], "category": CAT.get(x["league"], "club/men/senior/first")},
        "evidence": [{"kind": "owner_reviewed_fixture", "project_team_id": str(x["project_id"]), "provisional_team_row_id": str(x["provisional_row"]),
                      "archive_manifest_sha256": manifest, "data_commit": commit, "witnesses": wit,
                      "note": "见证都是挡在库外的接口比赛：同一赛事、开球同一分钟、主客同一边、常规时间比分一样。原件是数据分支存着的赛季页。unique_by_kickoff_and_score_in_original 为 false 的见证靠排除或前后一致定下，理由见 how_settled。"}]}
    ex = (good or twin)[0]
    rows[x["league"]].append((x["jc_name"], x["api_team"], x["api_name"], len(good), len(twin), sum(1 for w in good if w["opponent_kind"] == "已有对照"),
                              x["provisional_matches"].get(x["league"], 0), f"{ex['kickoff'][:10]} {ex['jc']} 对 {ex['opponent_jc']}（{ex['jc_score'][0]}:{ex['jc_score'][1]}）"))
json.dump(entries, open(sys.argv[4], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
n = sum(len(v) for v in rows.values()); L = []
L.append(f"# 第 28 件要批的队名：{n} 支队（Claude 12-23 备；数据分支 `{commit[:8]}`，断网、只读）")
L.append("")
L.append("**这批是什么**：竞彩卖过这些队的比赛，接口也给了同一场，可程序不认得接口这边的队，为了不存成两场，就把接口那一场整场挡在库外。批了以后，程序认得它们，挡在外面的比赛进库，这些队在同一赛事里以前的接口比赛也归到正式名字下面。")
L.append("")
L.append("**怎么核的**：不看队名，看比赛。竞彩的一场和接口的一场要同一赛事、开球同一分钟、主客同一边、常规时间比分一样，而且接口那边同开球同比分的只有这一场，才算一场见证。")
L.append("")
tot = collections.Counter()
for lg in ORDER:
    if lg not in rows: continue
    L.append(f"## {lg}（{len(rows[lg])} 支）"); L.append("")
    L.append("| 竞彩写的名字 | 接口队号／英文名 | 严的见证几场 | 其中对手已有生效对照的 | 一起归过来的老比赛 | 见证举一场（比分主队在前） |"); L.append("| --- | --- | --- | --- | --- | --- |")
    for jn, tid, an, g, tw, strong, prov, ex in rows[lg]:
        L.append(f"| {jn} | {tid} {an} | {g}" + (f"（另有 {tw} 场同开球同比分的不止一场，见下）" if tw else "") + f" | {strong} | {prov} | {ex} |")
        tot["见证"] += g; tot["另"] += tw; tot["老比赛"] += prov; tot["只有一场见证"] += g == 1; tot["没有严的见证"] += g == 0; tot["对手早认得"] += strong > 0
    L.append("")
strict_matches = len({w["api"] for x in c for w in x["witness"] if w["all_ok"]}); all_matches = len({w["api"] for x in c for w in x["witness"]})
L.append(f"合计：{n} 支队，见证用到 {all_matches} 场比赛，其中严的 {strict_matches} 场（一场比赛两队都在这批里的，两队各算一次，合 {tot['见证']} 队次）；{tot['只有一场见证']} 支队只有 1 场严的见证，{tot['没有严的见证']} 支队没有严的见证（见下）；{tot['对手早认得']} 支队至少有一场严的见证的对手已有生效对照；一起归过来的老比赛 {tot['老比赛']} 队次（同样两队各算一次）。")
loose = {}
for x in c:
    for w in x["witness"]:
        if not w["all_ok"]:
            assert [k for k, v in w["checks"].items() if not v] == ["原件里同开球同比分只有这一场"], w
            loose.setdefault(w["api"], (w, []))[1].append(x["jc_name"])
nostrict = [x["jc_name"] for x in sorted(c, key=lambda x: (ORDER.index(x["league"]), int(x["api_team"]))) if x["n_ok"] == 0]
L.append(""); L.append("## 要说明的"); L.append("")
L.append(f"1. **不算严的见证 {sum(len(v[1]) for v in loose.values())} 场次（{len(loose)} 场比赛）**：接口那边同开球、同比分的不止一场，靠排除或前后一致定的。逐场：")
for fid, (w, names) in sorted(loose.items()):
    L.append(f"   - {w['kickoff'][:10]} {w['jc']} ↔ 接口 {fid}（{w['api_home'][1]} {w['api_fulltime'][0]}:{w['api_fulltime'][1]} {w['api_away'][1]}），用在「{'」「'.join(names)}」：{WHY[fid]}。")
L.append(f"2. **没有严的见证的 {len(nostrict)} 支**：{'、'.join(nostrict)}。它们只有上面第 1 条那种见证。鸟栖沙岩＝295 另有旁证：#492（所有者 12-17 批过、等合并）里凭 144 场英文数据站的比赛对上过，那一条只管日职。")
L.append("3. **日本 4 支**（磐田喜悦、仙台七夕、鸟栖沙岩、大分三神）：#492 里批过的是日职那一条；这里是日乙这一条，同一支队、同一个接口队号。")
L.append("4. **只管见证所在的这一个赛事**。这些接口队号在别的赛事里还有 " + str(sum(v for x in c for k, v in x["provisional_matches"].items() if k != x["league"])) + " 队次老比赛，这一批不动，归第 4 件、第 16 件。")
L.append("5. **类别怎么写**：俱乐部写「俱乐部／男／成年／一队」；亚运男足写「国家队／男／U23／亚运队」（竞彩给它们单起了名字，例如「日本亚」）；亚运女足写「国家队／女／成年／标准」。这两种类别程序的格式认，可项目里以前没用过，要试合并才知道走不走得通。")
L.append("6. **还对不上的竞彩比赛 2 场**：jc:2041458、jc:2041478（2026-09-14 中国女对中国港女，竞彩记了两条、主客相反、都是「取消」；接口同一时刻有 China W 5:1 Hong Kong W）。没拿来当见证。")
L.append("7. **没试过的**：没跑试合并（归核对窗口）。批了以后挡着的比赛能不能进库、老比赛并过来会不会撞车，要试合并才知道。")
open(sys.argv[5], "w", encoding="utf-8").write("\n".join(L) + "\n")
print("队", n, dict(tot), "清单字数", len("\n".join(L)), "manifest", manifest[:12])
