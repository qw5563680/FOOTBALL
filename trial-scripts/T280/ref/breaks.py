"""T280：把参考改法逐处改坏，看测试拦不拦得住。用法：breaks.py <源码副本（会改，用完还原）> <rt.sh> <日志前缀>"""
import subprocess, sys
from pathlib import Path
W, RT, LOG = Path(sys.argv[1]), sys.argv[2], sys.argv[3]; G = "src/zucai/predict/goal_pricing/"
F = {"m": G + "model.py", "s": G + "same_level_form.py", "t": G + "t164_selection.py", "a": G + "t182_selection_audit.py", "v": G + "version_parameters.py"}
B = [
 ("m", "        own[_national_sides(data)] = national_sd**-2\n", "        pass\n", "宽度根本没用上"),
 ("m", "        own[_national_sides(data)] = national_sd**-2\n", "        own[:] = national_sd**-2\n", "俱乐部也一起放宽"),
 ("m", "        own[_national_sides(data)] = national_sd**-2\n", "        own[_national_sides(data)] += national_sd**-2\n", "在原来那一道上再加一道"),
 ("m", "        own[_national_sides(data)] = national_sd**-2\n", "        own[_national_sides(data)] = national_sd\n", "宽度没取平方的倒数"),
 ("m", "    penalty = np.r_[own, own, np.full(2 * g, group_penalty)]\n", "    penalty = np.r_[own, np.full(n, parameters.shrink**-2), np.full(2 * g, group_penalty)]\n", "只放宽进攻那一半"),
 ("m", "    open_penalty = (open_sd**-2 - 2 * own) / 4 if open_sd else np.zeros(n)\n", "    open_penalty = np.full(n, (open_sd**-2 - 2 * parameters.shrink**-2) / 4 if open_sd else 0.0)\n", "进球多不多那一半跟着变宽或变窄"),
 ("m", "0.5 * (pull @ both)", "pull @ both", "目标函数多算一倍"),
 ("m", "        gradient[n : 2 * n] += pull\n", "", "导数漏了防守那一半"),
 ("m", "    if level_sd or home_sd or open_sd or national_sd:\n", "    if level_sd or home_sd or open_sd:\n", "只开这一个时不起作用"),
 ("m", "            data, parameters, weights, level_sd, home_sd, open_sd, national_sd, **options\n", "            data, parameters, weights, level_sd, home_sd, open_sd, **options\n", "没传下去"),
 ("m", "    return 2 * np.bincount(data.attack, national[data.leagues], len(games)) > games\n", "    return 2 * np.bincount(data.attack, national[data.leagues], len(games)) >= games\n", "正好一半也算国家队"),
 ("m", "    return 2 * np.bincount(data.attack, national[data.leagues], len(games)) > games\n", "    return np.bincount(data.attack, national[data.leagues], len(games)) > 0\n", "踢过一场友谊赛的俱乐部也算国家队"),
 ("m", "    leagues = sorted(data.league_index, key=data.league_index.get)\n    national = np.array(", "    leagues = sorted(data.league_index, key=data.league_index.get, reverse=True)\n    national = np.array(", "赛事的次序对错了"),
 ("m", "        widths = (self.level_sd, self.home_sd, self.open_sd, self.national_sd)\n", "        widths = (self.level_sd, self.home_sd, self.open_sd)\n", "负数、不是数也收"),
 ("m", "    national_sd: float = 0.6\n", "    national_sd: float = 0.0\n", "起步是关着的"),
 ("s", "    return competition_kind(league) == \"national\" or league in _registered_national_leagues()\n", "    return competition_kind(league) == \"national\"\n", "只认成年男子队"),
 ("s", "    return competition_kind(league) == \"national\" or league in _registered_national_leagues()\n", "    return league in _registered_national_leagues()\n", "不认竞彩写的「国际赛」、麒麟杯"),
 ("s", "row[\"category\"].startswith(\"national/\")", "row[\"category\"].startswith(\"national\") or row[\"category\"].startswith(\"club/\")", "俱乐部赛事也算"),
 ("t", "    (\"national_sd\", (0.0, 0.4, 0.6, 0.8)),\n", "", "大考不挑这个宽度"),
 ("t", "    (\"national_sd\", (0.0, 0.4, 0.6, 0.8)),\n", "    (\"national_sd\", (0.4, 0.6, 0.8)),\n", "没有关掉这一档"),
 ("t", "        \"national_sd\",\n    }\n", "    }\n", "关着也报顶到边"),
 ("a", "        (\"national_sd\", \"国家队之间的差距另外放宽\", 0.0),\n", "", "报告里没有这一行"),
 ("a", "bool(teams & clubs) and between_national_sides(target[\"league\"])", "bool(teams & clubs)", "俱乐部比赛也算进这一行的场数"),
 ("a", "bool(teams & clubs) and between_national_sides(target[\"league\"])", "between_national_sides(target[\"league\"])", "两队都没踢过的也算进这一行"),
 ("v", "LEVEL_FIELDS = {\"level_sd\", \"home_sd\", \"open_sd\", \"national_sd\"}", "LEVEL_FIELDS = {\"level_sd\", \"home_sd\", \"open_sd\"}", "版本文件不认这个数"),
]
missed = []
START = int(sys.argv[4]) if len(sys.argv) > 4 else 1
for i, (k, old, new, why) in enumerate(B, 1):
    if i < START: continue
    p = W / F[k]; keep = p.read_bytes(); t = keep.decode()
    assert t.count(old) == 1, (i, t.count(old), old[:70])
    p.write_text(t.replace(old, new), encoding="utf-8")
    try:
        subprocess.run(["bash", RT, str(W), f"{LOG}_{i}.log", "tests/test_t280_national_width.py", "tests/test_t268_level_and_home.py"], check=False, timeout=300)
        text = Path(f"{LOG}_{i}.log").read_text(encoding="utf-8", errors="replace"); caught = "rc=0" not in text.splitlines()[-1]
    finally: p.write_bytes(keep)
    names = sorted({l.split("::")[1].split("[")[0].split(" ")[0] for l in text.splitlines() if l.startswith("FAILED")})
    print(i, "拦住" if caught else "★ 没拦住", why, names[:4], flush=True)
    if not caught: missed.append(i)
print("一共", len(B), "处，没拦住", missed)
