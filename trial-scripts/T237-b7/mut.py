"""故意改坏：mut.py <树> <跑一份测试的脚本>"""
import pathlib, subprocess, sys
tree, runner = sys.argv[1:3]; p = pathlib.Path(tree, "src/zucai/identity_clubs.py"); good = p.read_text(encoding="utf-8")
M = [
 ("不看男女", " and first[1] == second[1])", ")"),
 ("俱乐部也收", 'first[0] == second[0] == "national"', "first[0] == second[0]"),
 ("成年队也往少年队赛事带", ' and second[2] == "senior")', ")"),
 ("成年男队也收", '(first[1] == "women" and second[2] == "senior")', '(second[2] == "senior")'),
 ("少年队不收", 'first[2] != "senior" or ', ""),
 ("类别不同照旧拒", ' and not same_national_side(kind, target["category"])', ""),
 ("一律放行国家队", "            if not all(\n                same_national_side(source[\"team_category\"], row[\"target_category\"])\n                for source in row[\"sources\"]\n            ):\n", "            if False:\n"),
 ("照旧一律拒", "            if not all(\n                same_national_side(source[\"team_category\"], row[\"target_category\"])\n                for source in row[\"sources\"]\n            ):\n", "            if True:\n"),
 ("撞车不管", "        if row[\"clash\"]:\n            return label(row, \"collision\", CLASHED)\n", ""),
]
try:
    for name, a, b in M:
        assert good.count(a) == 1, (name, good.count(a)); p.write_text(good.replace(a, b), encoding="utf-8")
        r = subprocess.run(["bash", runner, tree, "tests/test_t237_national_sides.py"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        print(name, "抓到" if r.returncode == 1 else f"没抓到({r.returncode})", r.stdout.strip().splitlines()[-1][:60], flush=True)
finally:
    p.write_text(good, encoding="utf-8")
