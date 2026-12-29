"""T268 参考改法故意改坏，看新测试抓不抓得到。用法：mut.py <树> <one_test.sh> [只跑第几条…]"""
import subprocess, sys
tree, runner = sys.argv[1:3]; only = {int(n) for n in sys.argv[3:]}
D = f"{tree}/src/zucai/predict/goal_pricing"
M, S, T, V, A, F, W, R = (f"{D}/{n}.py" for n in ("model", "selection", "t164_selection", "version_parameters", "t182_selection_audit", "formal", "t157_model", "t164_replay"))
CASES = [
 (M, "    level_sd: float = 0.5\n", "    level_sd: float = 0.3\n", "起点的分层宽度变了"),
 (M, "    home_sd: float = 0.1\n", "    home_sd: float = 0.0\n", "起点的主场没开"),
 (M, "min(widths) < 0", "False", "负的宽度也收"),
 (M, "not np.isfinite(widths).all() or", "", "不是数也收"),
 (M, "        super().__post_init__()\n", "", "老的五个参数不查了"),
 (M, '(LevelParameters if "level_sd" in values else Parameters)', "LevelParameters", "五个键也当八个"),
 (M, "_level_groups(data) if level_sd else dict.fromkeys(data.team_index, \"\")", "_level_groups(data)", "没开分层也分组"),
 (M, "    home_penalty = home_sd**-2 if home_sd else 0.0\n", "    home_penalty = 0.0\n", "主场没收"),
 (M, "    home_penalty = home_sd**-2 if home_sd else 0.0\n", "    home_penalty = home_sd**-1 if home_sd else 0.0\n", "松紧算错"),
 (M, "gap = x[stop + k :] - x[stop + k :].mean()", "gap = x[stop + k :]", "往 0 收"),
 (M, "0.5 * home_penalty * (gap @ gap)", "home_penalty * (gap @ gap)", "目标函数少个一半"),
 (M, "        gradient[stop + k :] += home_penalty * gap\n", "", "导数漏了"),
 (M, "    curvature[stop + k :] += home_penalty\n", "", "尺子没跟上（只影响快慢）"),
 (M, "    group_bounds = (-6, 6) if level_sd else (0, 0)\n", "    group_bounds = (-6, 6)\n", "没开分层那一组也在动"),
 (M, "return (strengths, groups, levels) if level_sd else (strengths, {}, {})", "return strengths, groups, levels", "没开分层也带出组"),
 (M, '        level_sd = getattr(parameters, "level_sd", 0.0)\n', "        level_sd = 0.0\n", "参数里的分层没用上"),
 (M, '    home_sd = getattr(parameters, "home_sd", 0.0)\n', "    home_sd = 0.0\n", "参数里的主场没用上"),
 (M, "    if level_sd is None:\n", "    if not level_sd:\n", "单独传 0 被参数盖掉"),
 (M, "    if level_sd or home_sd or open_sd:\n", "    if level_sd or open_sd:\n", "只开主场时没走新路"),
 (M, "    if level_sd or home_sd or open_sd:\n", "    if level_sd or home_sd:\n", "只开开放时没走新路"),
 (M, "    open_sd: float = 0.1\n", "    open_sd: float = 0.0\n", "起点的开放没开"),
 (M, "(self.level_sd, self.home_sd, self.open_sd)", "(self.level_sd, self.home_sd)", "开放的宽度不查"),
 (M, '    open_sd = getattr(parameters, "open_sd", 0.0)\n', "    open_sd = 0.0\n", "参数里的开放没用上"),
 (M, "(open_sd**-2 - 2 * parameters.shrink**-2) / 4", "open_sd**-2 / 4", "在老的上面再加，不是换掉"),
 (M, "(open_sd**-2 - 2 * parameters.shrink**-2) / 4", "(open_sd**-2 - 2 * parameters.shrink**-2) / 2", "松紧差一倍"),
 (M, "0.5 * open_penalty * (both @ both)", "open_penalty * (both @ both)", "开放那一项少个一半"),
 (M, "        both = x[:n] + x[n : 2 * n]\n", "        both = x[:n] - x[n : 2 * n]\n", "收成了强弱那一半"),
 (M, "        gradient[:n] += open_penalty * both\n", "", "进攻那一半的导数漏了"),
 (M, "        gradient[n : 2 * n] += open_penalty * both\n", "", "防守那一半的导数漏了"),
 (M, "    curvature[: 2 * n] += open_penalty\n", "", "开放的尺子没跟上（只影响快慢）"),
 (S, 'LevelParameters() if "level_sd" in names else Parameters()', 'LevelParameters(level_sd=0.0, home_sd=0.0, open_sd=0.0) if "level_sd" in names else Parameters()', "从关着起步"),
 (T, '    ("level_sd", (0.0, 0.15, 0.3, 0.5, 0.9)),\n', '    ("level_sd", (0.15, 0.3, 0.5, 0.9)),\n', "候选里没有关"),
 (T, '    ("home_sd", (0.0, 0.05, 0.1, 0.2)),\n', '    ("home_sd", (0.05, 0.1, 0.2)),\n', "主场候选里没有关"),
 (T, '    ("open_sd", (0.0, 0.05, 0.1, 0.15)),\n', '    ("open_sd", (0.05, 0.1, 0.15)),\n', "开放候选里没有关"),
 (T, "used = [value for value in candidates if value]", "used = candidates", "关着也报顶边"),
 (T, '        "home_sd",\n', "", "主场顶边不报"),
 (T, '        "open_sd",\n', "", "开放顶边不报"),
 (V, "    if document.get(\"metric_profile\") == FULL_METRIC_PROFILE:\n        parameter_fields", "    if True:\n        parameter_fields", "老口径也收八个"),
 (V, "parameter_fields = [PARAMETER_FIELDS]", "parameter_fields = []", "完整口径五个的不收了"),
 (V, 'LEVEL_FIELDS = {"level_sd", "home_sd", "open_sd"}', 'LEVEL_FIELDS = {"level_sd", "home_sd"}', "少认一个新键"),
 (V, '        return read_parameters(self.document["parameters"])\n', '        from zucai.predict.goal_pricing.model import Parameters\n\n        return Parameters(**{k: v for k, v in self.document["parameters"].items() if k in PARAMETER_FIELDS})\n', "读回来丢了两个"),
 (A, '        ("level_sd", "联赛水平分层", 0.0),\n', '        ("level_sd", "联赛水平分层", 0.15),\n', "对照不是关着"),
 (A, '        ("open_sd", "各队开放程度往平均收", 0.0),\n', "", "报告里没有开放那一行"),
 (A, "tested = active if active != off else min(scores, key=scores.__getitem__)", "tested = active", "关着时没拿最好的去比"),
 (A, "            active != off,\n", "            True,\n", "开没开写错"),
 (A, "if n != off}", "}", "把关着自己也算候选"),
 (F, 'model.group_strengths.get(row["league"], (0.0, 0.0))', "(0.0, 0.0)", "展示的攻防没用组的水平"),
 (W, 'model.group_strengths.get(fixture["league"], (0.0, 0.0))', "(0.0, 0.0)", "新模型的底子没用组的水平"),
 (W, "else unseen[1] for i in (away, home)", "else unseen[0] for i in (away, home)", "防守拿成进攻"),
]
for i, (path, a, b, why) in enumerate(CASES, 1):
    if only and i not in only: continue
    s = open(path, encoding="utf-8").read(); assert s.count(a) == 1, (i, s.count(a), a)
    try:
        open(path, "w", encoding="utf-8").write(s.replace(a, b))
        r = subprocess.run(["bash", runner, tree, "-x", "tests/test_t268_level_and_home.py"], capture_output=True, text=True)
        print(i, "抓到" if r.returncode == 1 else f"没抓到 {r.returncode}", why, flush=True)
    finally:
        open(path, "w", encoding="utf-8").write(s)
