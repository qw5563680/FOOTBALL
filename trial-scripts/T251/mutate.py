"""把参考改法改坏几种，看测试抓不抓得住：mutate.py <改好的副本> <python> """
import os, subprocess, sys
from pathlib import Path

root, py = Path(sys.argv[1]), sys.argv[2]
p = root / "src/zucai/artifact_github.py"
good = p.read_text(encoding="utf-8")
MUT = {
    "不管少多少都认": ("if 0 <= surplus < 100 else None", "if 0 <= surplus else None"),
    "总数比列出来的少也认": ("if 0 <= surplus < 100 else None", "if surplus < 100 else None"),
    "头一遍就认": ("if not surplus or rows.keys() == previous:", "if True:"),
    "两遍只比个数": ("rows.keys() == previous:", "previous is not None and len(rows) == len(previous):"),
    "从来不认第二遍": ("                previous = rows.keys()\n", ""),
    "一次少一页的边界放宽一个": ("surplus < 100", "surplus <= 100"),
}
env = {k: v for k, v in os.environ.items() if k != "GITHUB_ACTIONS"} | {
    "PYTHONPATH": str(root / "src"), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
try:
    for name, (a, b) in MUT.items():
        assert good.count(a) == 1, name
        p.write_text(good.replace(a, b), encoding="utf-8")
        r = subprocess.run(["timeout", "60", "unshare", "-rn", py, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q", "--no-header", "tests/test_artifact_originals.py"], cwd=root, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        bad = [l.split("::")[1].split(" ")[0] for l in r.stdout.splitlines() if l.startswith("FAILED")]
        print(name, "→", "抓到" if bad else "没抓到", len(bad), bad)
finally:
    p.write_text(good, encoding="utf-8")
