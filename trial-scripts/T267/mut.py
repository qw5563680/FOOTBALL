"""T267 参考改法故意改坏，看新测试抓不抓得到。用法：mut.py <树> <one_test.sh>"""
import subprocess, sys
tree, runner = sys.argv[1:3]
API, CMD = f"{tree}/src/zucai/cloud_apis.py", f"{tree}/src/zucai/sources/fdorg_command.py"
CASES = [
 (API, "FDORG_AHEAD = 12", "FDORG_AHEAD = 10", "看得不够远"),
 (API, "if 0 < days < FDORG_AHEAD else None", "if days < FDORG_AHEAD else None", "手动只问今天的也多问"),
 (API, "if 0 < days < FDORG_AHEAD else None", "if False else None", "没多问"),
 (API, '                    meta["window_ahead"] = ahead\n', "                    pass\n", "没记下往后看几天"),
 (CMD, "spans.append((end, today + timedelta(days=ahead + 1)))", "spans.append((end, today + timedelta(days=ahead)))", "少一天"),
 (CMD, "spans.append((end, today + timedelta(days=ahead + 1)))", "spans.append((end + timedelta(days=1), today + timedelta(days=ahead + 1)))", "中间漏一天"),
 (CMD, "type(ahead) is not int or ahead <= days", "type(ahead) is not int", "比窗口短也放过"),
 (CMD, "type(ahead) is not int or ahead <= days", "ahead <= days", "不查类型"),
 (CMD, 'replay_meta["window_anchor_date"], replay_meta.get("window_ahead")', 'replay_meta["window_anchor_date"], 12', "老原件也当多看了"),
]
TESTS = ["tests/test_t267_look_ahead.py", "tests/test_t117_collection_report.py", "tests/test_fdorg_review.py", "tests/test_cloud_apis.py"]
for i, (path, a, b, why) in enumerate(CASES, 1):
    s = open(path, encoding="utf-8").read(); assert s.count(a) == 1, (i, s.count(a), a)
    try:
        open(path, "w", encoding="utf-8").write(s.replace(a, b))
        r = subprocess.run(["bash", runner, tree, "-x", *TESTS], capture_output=True, text=True)
        print(i, "抓到" if r.returncode == 1 else f"没抓到 {r.returncode}", why, flush=True)
    finally:
        open(path, "w", encoding="utf-8").write(s)
