"""把新程序逐处改坏，看新测试和相关老测试拦不拦得住。用法：breaks.py <源码副本> <rt.sh>"""
import subprocess, sys
from pathlib import Path
W, RT = Path(sys.argv[1]), sys.argv[2]
F = {"rel": "src/zucai/stats_release.py", "rows": "src/zucai/stats_rows.py", "inj": "src/zucai/injuries_archive.py",
     "dir": "src/zucai/stats_direct.py"}
B = [
 ("rel", "len(assets) <= DOWNLOAD_WORKERS", "len(assets) < 0", "几份也走公开地址"),
 ("rel", "        with ThreadPoolExecutor(DOWNLOAD_WORKERS) as pool:", "        with ThreadPoolExecutor(1) as pool:", "其实还是一条一条下"),
 ("rel", "            if off.is_set():\n                return False\n", "", "公开地址坏了还一直试"),
 ("rel", "                off.set()\n", "", "坏了不关公开地址"),
 ("rel", "                Path(dest).unlink(missing_ok=True)  # A shard cache must never keep half a file.\n", "", "留半截文件"),
 ("rel", "            if not done:\n                release.download(tag, name, dest)\n            yield dest\n\n", "            yield dest\n\n", "取不到的那份不补"),
 ("rel", "            if not done:\n                release.download(tag, name, dest)", "            if not done:\n                store.download(tag, name, dest)", "补的时候绕过技术数据那层报错"),
 ("rel", "                for task in waiting:\n                    task.cancel()\n", "                pass\n", "半路停了，排着的照下"),
 ("rel", "                    if len(waiting) == 2 * DOWNLOAD_WORKERS:\n", "                    if len(waiting) == 9999:\n", "一口气全排进去"),
 ("rel", "yield waiting.popleft().result()\n                while", "yield waiting.pop().result()\n                while", "次序乱了"),
 ("rel", "super().__init__(repository, token=\"\")", "super().__init__(repository)", "公开地址带上凭据"),
 ("rel", "            except (OSError, ValueError) as exc:\n                off.set()", "            except ValueError as exc:\n                off.set()", "网断了直接报错，不改走接口"),
 ("rows", "        if compressed in wanted:\n            next(downloads)\n", "        next(downloads, None)\n", "缓存里有的也往前走一格"),
 ("rows", "        if cache is None or not compressed.exists()\n    ]", "        if cache is None\n    ]", "有缓存时缺的不下"),
 ("rows", "    if tag is not None and not shards:", "    if tag is not None and shards is None:", "没有这个库不报错"),
 ("inj", "        missing.append((asset, path, staged))\n", "        missing.append((asset, staged, staged))\n", "回执放错地方"),
 ("inj", "            shutil.copyfile(path, staged)\n            continue\n", "            shutil.copyfile(path, staged)\n", "本地有的回执又下一遍"),
 ("inj", "        verify_bytes(staged, asset[\"sha256\"], asset[\"size\"])\n        prepared.append", "        prepared.append", "回执不验"),
 ("dir", "        if match_id not in self.sides:\n", "        if True:\n", "每一行还是重认一遍主客编号"),
 ("dir", "        sides = self.sides[match_id]\n", "        sides = next(iter(self.sides.values()))\n", "拿头一场的编号去对别的场"),
]
T = "tests/test_t283_download_ahead.py tests/test_t188_streaming.py tests/test_t188_daily.py tests/test_stats_rows.py tests/test_injuries_archive.py tests/test_t153_technical_callers.py tests/test_t154_trial_restore.py".split()
bad = 0
for key, old, new, name in B:
    p = W / F[key]; keep = p.read_text(encoding="utf-8"); n = keep.count(old)
    assert n == 1, (name, n)
    p.write_text(keep.replace(old, new), encoding="utf-8")
    try: subprocess.run(["bash", RT, str(W), "/tmp/t283_break.log", *T], timeout=400)
    finally: p.write_text(keep, encoding="utf-8")
    log = Path("/tmp/t283_break.log").read_text(errors="replace"); caught = "rc=0" not in log.splitlines()[-1]
    names = sorted({l.split("::")[1].split("[")[0].split(" ")[0] for l in log.splitlines() if l.startswith("FAILED") and "::" in l})
    bad += not caught; print("拦住" if caught else "**漏了**", name, "←", "、".join(names[:3]), flush=True)
print("漏", bad)
