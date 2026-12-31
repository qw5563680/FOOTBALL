"""把新程序逐处改坏，看新测试拦不拦得住；没拦住再跑相关老测试。用法：breaks.py <源码副本> <rt.sh> <日志> <甲|乙> [只跑第几处,…]"""
import subprocess, sys
from pathlib import Path
W, RT, LOG, PART = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
G = "src/zucai/predict/goal_pricing/"
F = {"learn": G + "learned_competitions.py", "his": G + "history.py", "sch": G + "known_schedule.py", "form": G + "same_level_form.py",
     "reg": "src/zucai/league_registry.py", "nat": "src/zucai/nations.py", "ident": "src/zucai/sources/apif_national_identity.py",
     "map": "data/league_map.json", "cat": "data/identity_categories.json", "senior": "data/model/national_team_training.json", "pages": "data/api_football/world_season_pages.json",
     "model": G + "model.py", "ctx": G + "t164_context.py", "rep": G + "t164_replay.py", "text": G + "t164_report.py", "sel": G + "t164_selection.py", "aud": G + "t182_selection_audit.py", "ver": G + "version_parameters.py"}
A = [
 ("learn", ' if route.get("history_only"))', ")", "所有赛事都当成只供学习"),
 ("learn", 'return frozenset(route["config"]["league"] for route in _routes())', 'return frozenset(route["config"]["league"] for route in _routes() if route.get("new_model_only"))', "国内那 241 个还出考题"),
 ("learn", ' if route.get("new_model_only")\n', "\n", "国内那 241 个老版本也读不到了"),
 ("learn", 'or any(not key.startswith("apif:") for key in row.get("member_ids", (row["match_id"],)))', "or False", "在售的比赛也去掉"),
 ("learn", "or any(not key", "or all(not key", "在售的那场有接口一份就去掉"),
 ("learn", 'row.get("member_ids", (row["match_id"],))', 'row["member_ids"]', "赛程表的行没有同场编号就报错"),
 ("his", "rows = _full_training_rows(rows) if full_profile else without(rows, full_version_only())", "rows = _full_training_rows(rows) if full_profile else rows", "老版本也读"),
 ("his", "rows = _full_training_rows(rows) if full_profile else without(rows, full_version_only())", "rows = without(rows, full_version_only())\n        rows = _full_training_rows(rows) if full_profile else rows", "完整版也不读"),
 ("his", "rows = without(self._known_results(upper), learn_only())", "rows = self._known_results(upper)", "照旧出考题"),
 ("his", "rows = without(self._known_results(upper), learn_only())", "rows = without(self._known_results(upper), full_version_only())", "只去国际的，国内的还考"),
 ("sch", '    if entry.get("identity_national"):\n        return "national"\n', "", "国家队赛事归成俱乐部的"),
 ("sch", 'return "tournament" if entry["config"].get("api_country") == "World" else "cup"', 'return "cup"', "国际俱乐部赛事归成国内杯赛"),
 ("sch", 'return "tournament" if entry["config"].get("api_country") == "World" else "cup"', 'return "tournament"', "国内杯赛归成国际赛事"),
 ("sch", "        if not full_profile:\n            rows = without(rows, full_version_only())\n", "", "老版本的赛程里也有"),
 ("sch", "        if not full_profile:\n            rows = without(rows, full_version_only())\n", "        rows = without(rows, full_version_only())\n", "完整版的赛程里也没有"),
 ("form", '            and config.get("api_country") != "World"\n', "", "国际俱乐部赛事按国内杯赛算近况"),
 ("reg", '    _require(\n        entry.get("history_only", False) or not entry.get("new_model_only", False),\n        "new_model_only needs history_only",\n    )\n', "", "两个开关不用一起开"),
 ("reg", 'for field in ("technical", "history_only", "new_model_only"):', 'for field in ("technical", "history_only"):', "新开关不查真假"),
 ("reg", '            "new_model_only",\n        ),\n    )', '        ),\n    )', "登记表不认新开关"),
 ("nat", "senior = classified_senior_leagues()", "senior = {'世界杯', '国际友谊赛'}", "批过的国家队不能写这些赛事"),
 ("ident", "(1, 4, 10, 32, 849, 913, 960, 1222)", "(1, 4, 10, 32, 960, 1222)", "欧洲球队写了波罗的海杯也不算"),
 ("map", '"identity_confederation": "CONMEBOL"', '"identity_confederation": "CAF"', "足联登记错"),
 ("senior", '    "1038": "泰王杯",\n', "", "国家队赛事清单漏一个"),
 ("pages", "[]", '[{"league_id": 11, "name": "CONMEBOL Sudamericana", "seasons": [2023]}]', "登记过的还留在探测名单上"),
]
C = [
 ("his", "self._known_results(cutoff), left_out if full_profile else full_version_only()", "self._known_results(cutoff), left_out", "老版本又读得到了"),
 ("his", "self._known_results(cutoff), left_out if full_profile else full_version_only()", "self._known_results(cutoff), frozenset() if full_profile else full_version_only()", "开关关了照样读"),
 ("learn", 'switch = "extra_nations" if route.get("identity_national") else "extra_clubs"', 'switch = "extra_clubs" if route.get("identity_national") else "extra_nations"', "两个开关管反了"),
 ("learn", "if not getattr(parameters, switch, True)", "if getattr(parameters, switch, True)", "开关反着用"),
 ("learn", "getattr(parameters, switch, True)", "getattr(parameters, switch, False)", "老参数没有开关就当成关"),
 ("model", "            or any(type(switch) is not bool for switch in switches)\n", "", "开关写成数字也收"),
 ("model", "    extra_clubs: bool = True\n", "    extra_clubs: bool = False\n", "俱乐部那一组一开始是关的"),
 ("ctx", "metric_profile=FULL_METRIC_PROFILE, left_out=left_out\n", "metric_profile=FULL_METRIC_PROFILE\n", "读历史那一步没把开关传下去"),
 ("ctx", "            left_out=switched_off(parameters),\n", "", "拟合那一步没看开关"),
 ("rep", "        return [scores[each] for each in params]\n\n    def _base_scores", "        return list(scores.values())\n\n    def _base_scores", "分组算完，次序乱了"),
 ("rep", "group = [each for each in params if switched_off(each) == left_out]", "group = list(params)", "一组里混着别的开关"),
 ("rep", "self.corpus, cutoff, neutral_venues=self.neutral_venues, left_out=left_out\n", "self.corpus, cutoff, neutral_venues=self.neutral_venues\n", "选参那一步没把开关传下去"),
 ("rep", "for left_out in dict.fromkeys(map(switched_off, params)):", "for left_out in map(switched_off, params):", "同一份历史读好几遍"),
 ("sel", '    ("extra_nations", (True, False)),\n', "", "国家队那个开关不进选参"),
 ("sel", '    ("extra_clubs", (True, False)),\n', "", "俱乐部那个开关不进选参"),
 ("aud", "result[key] = Comparison(label, use, without, getattr(parameters, key))", "result[key] = Comparison(label, use, without, True)", "选参关掉的，表里还写用"),
 ("aud", "replace(chosen, parameters=replace(parameters, **{key: read})) for read in (True, False)", "replace(chosen, parameters=replace(parameters, **{key: read})) for read in (False, True)", "用和不用写反"),
 ("aud", 'if row["league"] in leagues for side in SIDES}', 'if row["league"] in leagues for side in ("home",)}', "只认主队踢过"),
 ("aud", "not sides.isdisjoint(teams)", "sides <= teams", "两队都踢过才算"),
 ("aud", '    "extra_clubs": "两队都没在新补的俱乐部国际赛事里踢过",\n', "", "没数的时候说不出为什么"),
 ("ver", '            type(value) not in ((bool,) if field in SWITCH_FIELDS else (int, float))\n            for field, value in params.items()\n', "            type(value) not in (bool, int, float) for value in params.values()\n", "宽度写成真假也收"),
 ("ver", 'LEVEL_FIELDS = {"level_sd", "home_sd", "open_sd", "national_sd", *SWITCH_FIELDS}', 'LEVEL_FIELDS = {"level_sd", "home_sd", "open_sd", "national_sd"}', "版本文件不带两个开关"),
]
B, FIRST, T = {
 "甲": (A, ["tests/test_t279_international_competitions.py"], "tests/test_t156_national_identity.py tests/test_t197_domestic_leagues.py tests/test_t272_world_season_pages.py tests/test_t65_daily_scope.py tests/test_t65_reviewed_routes.py".split()),
 "乙": (C, ["tests/test_t279_exam_switches.py"], "tests/test_t164_replay.py tests/test_t164_selection.py tests/test_t182_selection_audit.py tests/test_t268_level_and_home.py tests/test_t280_national_width.py".split()),
}[PART]
only = {int(n) for n in sys.argv[5].split(",")} if len(sys.argv) > 5 else set()
T = [t for t in T if (W / t).exists()]
count = lambda key, old: (W / F[key]).read_text(encoding="utf-8").count(old)
wrong = [(name, count(key, old)) for key, old, new, name in B if count(key, old) != 1 and key != "map"]
assert not wrong, wrong
bad = 0
for n, (key, old, new, name) in enumerate(B, 1):
    if only and n not in only: continue
    p = W / F[key]; keep = p.read_text(encoding="utf-8")
    cut = keep.index("\"league\": \"南美杯\"") if key == "map" else 0  # 登记表改新加的那一条
    p.write_text(keep[:cut] + keep[cut:].replace(old, new, 1), encoding="utf-8")
    where = "新测试"
    try:
        subprocess.run(["bash", RT, str(W), LOG, *FIRST], timeout=400)
        if "rc=0" in Path(LOG).read_text(errors="replace").splitlines()[-1]:
            where = "老测试"; subprocess.run(["bash", RT, str(W), LOG, *T], timeout=900)
    except subprocess.TimeoutExpired: Path(LOG).write_text("卡住\nrc=timeout\n")
    finally: p.write_text(keep, encoding="utf-8")
    lines = Path(LOG).read_text(errors="replace").splitlines(); caught = "rc=0" not in lines[-1]; bad += not caught
    failed = [l.split("::")[-1][:70] for l in lines if l.startswith(("FAILED", "ERROR"))]
    print(f"{n:2d} {'拦住' if caught else '★没拦住'} {where if caught else ''} {name} | {failed[:2]}", flush=True)
print("完，没拦住", bad, flush=True)
