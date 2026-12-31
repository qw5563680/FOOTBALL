"""把新程序逐处改坏，看新测试和相关老测试拦不拦得住。用法：breaks.py <源码副本> <rt.sh> <日志>"""
import subprocess, sys
from pathlib import Path
W, RT, LOG = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
F = {"rel": "src/zucai/stats_release.py", "rows": "src/zucai/stats_rows.py", "inj": "src/zucai/injuries_archive.py",
     "dir": "src/zucai/stats_direct.py"}
B = [
 ("rel", "len(assets) <= DOWNLOAD_WORKERS", "len(assets) < 0", "几份也走公开地址"),
 ("rel", "        with ThreadPoolExecutor(DOWNLOAD_WORKERS) as pool:", "        with ThreadPoolExecutor(1) as pool:", "其实还是一条一条下"),
 ("rel", "            if off.is_set():\n                return False\n", "", "公开地址坏了还一直试"),
 ("rel", "                off.set()\n", "", "坏了不关公开地址"),
 ("rel", "                Path(dest).unlink(missing_ok=True)  # A shard cache must never keep half a file.\n", "", "留半截文件"),
 ("rel", "            if not done:\n                release.download(tag, name, dest)\n", "", "取不到的那份不补"),
 ("rel", "            if not done:\n                release.download(tag, name, dest)", "            if not done:\n                store.download(tag, name, dest)", "补的时候绕过技术数据那层报错"),
 ("rel", "                for task in waiting:\n                    task.cancel()\n", "                pass\n", "半路停了，排着的照下"),
 ("rel", "                    if len(waiting) == 2 * DOWNLOAD_WORKERS:\n", "                    if len(waiting) == 9999:\n", "一口气全排进去"),
 ("rel", "yield waiting.popleft().result()\n                while", "yield waiting.pop().result()\n                while", "次序乱了"),
 ("rel", "super().__init__(repository, token=\"\")", "super().__init__(repository)", "公开地址带上凭据"),
 ("rel", "            except Exception as exc:  # Whatever went wrong here, the API copy still decides.\n", "            except (OSError, ValueError) as exc:\n", "只认网断了和内容不对，转走没说去哪就停"),
 ("rel", "            except Exception as exc:  # Whatever went wrong here, the API copy still decides.\n", "            except (KeyError, ValueError) as exc:\n", "网断了直接报错，不改走接口"),
 ("rel", "                if sha256(dest) != digest:\n                    raise ValueError(\"公开地址的内容和清单不符\")\n", "", "公开地址给错了内容不当回事"),
 ("rel", "    with closing(store.public_ahead(assets)) as saved:\n        for (tag, name, dest, _), done in zip(assets, saved, strict=True):\n",
         "    if saved := store.public_ahead(assets):\n        for (tag, name, dest, _), done in zip(assets, saved, strict=True):\n", "停的时候不收公开地址那几条线"),
 ("rel", "                threads.store.quick = True\n", "", "公开地址照旧等 120 秒、试四次"),
 ("rel", "return (30, RETRY_WAITS[:1]) if self.quick", "return (120, RETRY_WAITS[:1]) if self.quick", "公开地址还等 120 秒"),
 ("rel", "return (30, RETRY_WAITS[:1]) if self.quick", "return (30, RETRY_WAITS) if self.quick", "公开地址还试四次"),
 ("rel", "return (30, RETRY_WAITS[:1]) if self.quick", "return (30, ()) if self.quick", "公开地址一次都不再试"),
 ("rel", "for attempt, wait in enumerate((*self._patience()[1], None), 1):", "for attempt, wait in enumerate((*RETRY_WAITS, None), 1):", "正文断了，公开地址还重下四遍"),
 ("rel", "    quick = False  # Give up early where another route can take over.\n", "    quick = True\n", "接口那条也只试两次"),
 ("rel", "        super().__init__(repository, token=\"\")\n", "        super().__init__(repository, token=\"\")\n        self.quick = True\n", "试跑只有公开地址，也只试两次"),
 ("rows", "            if compressed in wanted:\n                next(downloads)\n", "            next(downloads, None)\n", "缓存里有的也往前走一格"),
 ("rows", "        if cache is None or not compressed.exists()\n    ]", "        if cache is None\n    ]", "有缓存时缺的不下"),
 ("rows", "    if tag is not None and not shards:", "    if tag is not None and shards is None:", "没有这个库不报错"),
 ("rows", "    with closing(fetch(release, missing)) as downloads:\n        for shard, compressed in shards:\n", "    if downloads := fetch(release, missing):\n        for shard, compressed in shards:\n", "分片那一步报错时不收线"),
 ("rows", "        closing(\n            _download_shards(\n                block,\n", "        _open(\n            _download_shards(\n                block,\n", "还原报错时不收线就删文件夹"),
 ("rows", "            with closing(\n                _download_shards(previous, Path(temporary), release, shard_cache=shard_cache)\n            ) as prepared:\n", "            if prepared := _download_shards(\n                previous, Path(temporary), release, shard_cache=shard_cache\n            ):\n", "存档核旧行报错时不收线"),
 ("inj", "        missing.append((asset, path, staged))\n", "        missing.append((asset, staged, staged))\n", "回执放错地方"),
 ("inj", "            shutil.copyfile(path, staged)\n            continue\n", "            shutil.copyfile(path, staged)\n", "本地有的回执又下一遍"),
 ("inj", "            verify_bytes(staged, asset[\"sha256\"], asset[\"size\"])\n            prepared.append", "            prepared.append", "回执不验"),
 ("inj", "    with closing(fetch(release, assets)) as downloads:\n", "    if downloads := fetch(release, assets):\n", "回执那一步报错时不收线"),
 ("dir", "        if match_id not in self.sides:\n", "        if True:\n", "每一行还是重认一遍主客编号"),
 ("dir", "        sides = self.sides[match_id]\n", "        sides = next(iter(self.sides.values()))\n", "拿头一场的编号去对别的场"),
]
FIRST = ["tests/test_t283_download_ahead.py"]  # 先跑新测试；没拦住，再跑下面这些老的
T = "tests/test_injuries_archive.py tests/test_stats_release.py tests/test_stats_rows.py tests/test_t153_technical_callers.py tests/test_t154_trial_restore.py tests/test_t188_daily.py tests/test_t188_streaming.py tests/test_t227_release_retry.py".split()
bad = 0
for key, old, new, name in B:
    p = W / F[key]; keep = p.read_text(encoding="utf-8"); n = keep.count(old)
    assert n == 1, (name, n)
for key, old, new, name in B:
    p = W / F[key]; keep = p.read_text(encoding="utf-8")
    text = keep.replace(old, new)
    if "_open(" in new: text = text.replace("def _download_shards(", "class _open:\n    def __init__(self, it):\n        self.it = it\n\n    def __enter__(self):\n        return self.it\n\n    def __exit__(self, *_):\n        return False\n\n\ndef _download_shards(", 1)
    p.write_text(text, encoding="utf-8")
    try:
        subprocess.run(["bash", RT, str(W), LOG, *FIRST], timeout=400)
        if "rc=0" in Path(LOG).read_text(errors="replace").splitlines()[-1]: subprocess.run(["bash", RT, str(W), LOG, *T], timeout=600)
    except subprocess.TimeoutExpired: Path(LOG).write_text("卡住\nrc=timeout\n")
    finally: p.write_text(keep, encoding="utf-8")
    log = Path(LOG).read_text(errors="replace"); last = log.splitlines()[-1]; caught = "rc=0" not in last
    names = sorted({l.split("::")[1].split("[")[0].split(" ")[0] for l in log.splitlines() if l.startswith("FAILED") and "::" in l})
    bad += not caught; print("拦住" if caught else "**漏了**", name, "←", "、".join(names[:3]) or last, flush=True)
print("改坏", len(B), "漏", bad)
