"""T259 参考改法故意改坏，看新测试抓不抓得到。用法：mut.py <树> <跑一份测试的脚本> [只跑第几条…]"""
import subprocess, sys
tree, runner = sys.argv[1:3]; only = {int(n) for n in sys.argv[3:]}
D = f"{tree}/src/zucai/predict/goal_pricing"
H, C, M, R, T = (f"{D}/{n}.py" for n in ("absence_history", "t164_context", "t164_model", "t164_replay", "t150_report"))
CASES = [
 (H, "        if self.full_profile and backfill_allowed:\n", '        if self.full_profile and mode == "training":\n', "赛后七天内采到的那种没算进来"),
 (H, "daily is not None and (mode == OPTIMISTIC_REFERENCE or daily.available < cutoff)", "daily is not None and daily.available < cutoff", "赛后采到的仍按可知时间挡"),
 (H, "        obs, cells = self._lookup(row, cutoff, OPTIMISTIC_REFERENCE)\n", '        obs, cells = self._lookup(row, cutoff, "cutoff")\n', "后来的名单没读"),
 (C, '            if any((target.get(f"{side}_absence") or {}).get("listed") for side in _SIDES):\n                continue\n', "", "正式有名单的也换掉"),
 (C, "absence_roster=roster, later_absences=True", "absence_roster=roster", "没打记号"),
 (C, "absence_roster=roster, later_absences=True", "later_absences=True", "没带人"),
 (C, "            if any(roster is not None for roster in rosters):\n", "            if True:\n", "一份都没有也算有"),
 (M, '        elif not training and row.get("later_absences"):\n', '        elif row.get("later_absences"):\n', "训练也听记号"),
 (M, '        elif not training and row.get("later_absences"):\n', "        elif not training:\n", "正式那份的门开了"),
 (R, "rows[index] = dict(row, used=True)", "rows[index] = dict(row, used=False)", "用没用上写错"),
 (R, "            for index, row in zip(later, changed, strict=True):\n", "            for index, (_, row) in enumerate(zip(later, changed, strict=True)):\n", "写到别的场去了"),
 (R, "            rows = [dict(row, used=False) for row in predictions[primary]]\n", '            rows = [dict(row, used=False) for row in predictions["t164-base"]]\n', "没变的场抄错了底"),
 (R, "                rows[index] = dict(row, used=True)\n", "                rows[index] = dict(row, used=True)\n                predictions[primary][index] = row\n", "后来的那份盖掉了正式那行"),
 (R, "        if self.metric_profile == FULL_METRIC_PROFILE:\n            # Display only.", "        if True:\n            # Display only.", "老口径也多一行"),
 (T, 'scores[pool]["later_absences"], scores[pool][primary]', 'scores[pool][primary], scores[pool]["later_absences"]', "谁减谁反了"),
 (T, '            if (row["predictions"].get("later_absences") or {}).get("used")\n', '            if row["predictions"].get("later_absences")\n', "没变的场也算进来"),
 (T, '    if any("later_absences" in row["predictions"] for row, _, _ in blocks["combined"]):\n', "    if True:\n", "老产物也多一节"),
 (T, '        yield "### 只给看、不算数：后来才有的名单也用上"\n', '        yield "### 后来才有的名单也用上"\n', "没写不算数"),
]
for i, (path, old, new, why) in enumerate(CASES, 1):
    if only and i not in only: continue
    s = open(path, encoding="utf-8").read(); assert s.count(old) == 1, (i, s.count(old))
    open(path, "w", encoding="utf-8").write(s.replace(old, new))
    try: r = subprocess.run(["bash", runner, tree, "tests/test_t259_later_absences.py", "tests/test_t164_replay.py", "-x"], capture_output=True, text=True)
    finally: open(path, "w", encoding="utf-8").write(s)
    print(i, "抓到" if r.returncode == 1 else f"没抓到（{r.returncode}）", why, flush=True)
