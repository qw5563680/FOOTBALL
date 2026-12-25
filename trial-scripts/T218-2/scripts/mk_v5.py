# 试改第五版：在第三版上加一个名单「每天问伤停、不看目录开关的赛事」= 原来 11 项 + 欧冠、欧罗巴、俄超。
# 只改试改副本里的 stats_scope.py；模型那边用的 INJURY_LEAGUES 不动。
# 用法：mk_v5.py <试改副本根>
import sys
from pathlib import Path

path = Path(sys.argv[1]) / "src/zucai/stats_scope.py"
text = path.read_text(encoding="utf-8")


def swap(old, new):
    global text
    assert text.count(old) == 1, (text.count(old), old[:50])
    text = text.replace(old, new)


swap(
    "LEGACY_INJURY_LEAGUES = frozenset({39, 140, 135, 78, 61, 88, 119, 113, 103, 253, 188})\n",
    "LEGACY_INJURY_LEAGUES = frozenset({39, 140, 135, 78, 61, 88, 119, 113, 103, 253, 188})\n"
    "# Asked for injuries every season, whatever the directory flag says (it lags a new season).\n"
    "ALWAYS_INJURY_LEAGUES = LEGACY_INJURY_LEAGUES | frozenset({2, 3, 235})\n",
)
swap(
    '    if (endpoint == "injuries" and league_id in LEGACY_INJURY_LEAGUES) or (',
    '    if (endpoint == "injuries" and league_id in ALWAYS_INJURY_LEAGUES) or (',
)
path.write_text(text, encoding="utf-8")
print("ok")
