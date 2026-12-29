"""升降级附加赛 8 场的名单条目（芬超 6、韩职 2）：并进 league_adjustments.json 的副本，用项目自己的读法验一遍。用法：mk8.py <仓库> <出口目录>（PYTHONPATH=src）"""
import json, sys
from pathlib import Path
repo, out = Path(sys.argv[1]), Path(sys.argv[2])
W21 = "https://en.wikipedia.org/wiki/2021_Veikkausliiga"; W22 = "https://en.wikipedia.org/wiki/2022_Veikkausliiga"; W26 = "https://en.wikipedia.org/wiki/2026_Veikkausliiga"
KT1 = "https://www.koreatimes.co.kr/sports/20261210/opening-leg-of-k-league-promotion-playoffs-ends-in-draw"; KT2 = "https://www.koreatimes.co.kr/sports/20261212/gwangju-fc-staying-put-in-k-league-1-for-27-after-winning-playoffs"
FS = "https://www.flashscore.com/news/soccer-veikkausliiga-all-square-after-first-leg-as-pk-35-and-jaro-fight-for-place-in-veikkausliiga/0Is9wNfJ/"
FD = "football-data 的芬兰文件把它和联赛放在一起，没有轮次。"
def e(league, season, key, home, away, kickoff, evidence, note): return dict(league=league, season=season, kind="playoff", evidence=evidence, note=note, match_id=key, home=home, away=away, kickoff_utc=kickoff)
new = [
    e("芬超", "2021", "fd:FIN:20211103:rovaniemi:ac-oulu", "Rovaniemi", "AC奥卢", "2021-11-03T16:30:00Z", [W21], "2021 年芬超升降级附加赛第一回合：第二级的罗瓦涅米 2-1 芬超第 11 名 AC奥卢。不是芬超联赛的比赛；" + FD),
    e("芬超", "2021", "fd:FIN:20211107:ac-oulu:rovaniemi", "AC奥卢", "Rovaniemi", "2021-11-07T14:00:00Z", [W21], "2021 年芬超升降级附加赛第二回合：AC奥卢 2-0 罗瓦涅米，总分 3-2 留在芬超。不是芬超联赛的比赛；" + FD),
    e("芬超", "2022", "fd:FIN:20221017:tps:jaro", "TPS图尔", "雅罗", "2022-10-17T15:30:00Z", [W22], "2022 年芬兰第二级的升级附加赛决赛：第二名 TPS图尔 4-0 第三名雅罗，胜者去打升降级附加赛。两队都不是芬超球队；" + FD),
    e("芬超", "2022", "fd:FIN:20221020:tps:lahti", "TPS图尔", "拉赫蒂", "2022-10-20T15:30:00Z", [W22], "2022 年芬超升降级附加赛第一回合：第二级的 TPS图尔 1-1 芬超第 11 名拉赫蒂。不是芬超联赛的比赛；" + FD),
    e("芬超", "2022", "fd:FIN:20221023:lahti:tps", "拉赫蒂", "TPS图尔", "2022-10-23T14:00:00Z", [W22], "2022 年芬超升降级附加赛第二回合：拉赫蒂 2-1 TPS图尔，总分 3-2 留在芬超。不是芬超联赛的比赛；" + FD),
    e("芬超", "2026", "fd:FIN:20261021:pk-35:jaro", "PK-35", "雅罗", "2026-10-21T15:30:00Z", [FS, W26], "2026 年芬超升降级附加赛第一回合：第二级的 PK-35 1-1 芬超第 11 名雅罗。不是芬超联赛的比赛；" + FD),
    e("韩职", "2026", "apif:1654424", "apif:team:2749", "光州", "2026-12-09T10:00:00Z", [KT1], "2026 年韩职升降级附加赛第一回合：韩职K2 第 3 名首尔衣恋 1-1 韩职最后一名光州。不是韩职联赛的比赛；接口给的轮次名认不出是附加赛。"),
    e("韩职", "2026", "apif:1654425", "光州", "apif:team:2749", "2026-12-12T05:00:00Z", [KT2], "2026 年韩职升降级附加赛第二回合：九十分钟 1-1，加时光州 2-1 胜，总分 3-2 留在韩职。不是韩职联赛的比赛；接口给的轮次名认不出是附加赛。"),
]
doc = json.loads((repo / "data/model/league_adjustments.json").read_text(encoding="utf-8")); doc["adjustments"] += new
(out / "playoff_8.json").write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
(out / "league_adjustments_try.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("条目", len(new), "并完", len(doc["adjustments"]))
from zucai.predict.goal_pricing import league_standings as L
print([n for n in dir(L) if n.startswith("read")])
