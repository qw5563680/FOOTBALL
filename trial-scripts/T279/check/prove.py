"""从单子里剪出两份补丁，贴一遍，看树对不对。用法：prove.py <单子.md> <仓库> <出口文件夹>"""
import hashlib, os, re, subprocess, sys
text = open(sys.argv[1], encoding="utf-8").read(); repo, out = sys.argv[2], sys.argv[3]; os.makedirs(out, exist_ok=True)
blocks = re.findall(r"^(`{3,4})(\w*)\n(.*?)^\1$", text, re.S | re.M); diffs = [b for f, k, b in blocks if f == "````" and k == "diff"]; assert len(diffs) == 2
for n, d in enumerate(diffs): open(f"{out}/{n}.patch", "w", encoding="utf-8").write(d); print(n, len(d.encode()), hashlib.sha256(d.encode()).hexdigest())
def git(*a, idx): return subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, check=True, env=dict(os.environ, GIT_INDEX_FILE=idx)).stdout.strip()
M, B40, GEN = "536666b13eacea60a81c15ae4787cf0b3c17d21b", "08b48454a39814e58f4cfaa584787de45390e729", "bf1d4cb7b656afebd69e9a71dd7c049f6b71ec42"
i = f"{out}/idx1"; git("read-tree", M, idx=i); git("apply", "--cached", f"{out}/0.patch", idx=i)
for f in ("data/league_map.json", "data/identity_categories.json", "data/api_football/season_coverage.json", "data/api_football/world_season_pages.json"): git("update-index", "--cacheinfo", "100644," + git("rev-parse", f"{GEN}:{f}", idx=i) + "," + f, idx=i)
one = git("write-tree", idx=i); print("甲", one, one == GEN)
two = subprocess.run(["git", "-C", repo, "merge-tree", "--write-tree", sys.argv[4], sys.argv[5]], capture_output=True, text=True).stdout.split()[0]; print("主干＋甲＋#640", two, two == B40)
i = f"{out}/idx2"; git("read-tree", two, idx=i); git("apply", "--cached", f"{out}/1.patch", idx=i); print("乙", git("write-tree", idx=i))
