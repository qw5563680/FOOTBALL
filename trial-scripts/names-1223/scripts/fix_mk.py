import sys
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
def sub(old, new):
    global s
    assert s.count(old) == 1, (old[:40], s.count(old)); s = s.replace(old, new)
sub('d = json.load(open(sys.argv[1], encoding="utf-8")); n = json.load(open(sys.argv[2], encoding="utf-8"))',
    'd = json.load(open(sys.argv[1], encoding="utf-8")); n = json.load(open(sys.argv[2], encoding="utf-8")); els = json.load(open(sys.argv[4], encoding="utf-8"))')
sub('''teams_need = {}
for r in need:
    for s in by[r["api"]]["sides"]:
        if not s["bound"] and not s["t209"]: teams_need[(r["league"], s["id"])] = s["name"]
''', '''def other(lg, tid): return els[f"{lg}:{tid}"]["alias"]
need_new = [r for r in need if any(not s["bound"] and not s["t209"] and not other(r["league"], s["id"]) for s in by[r["api"]]["sides"])]
need_else = [r for r in need if r not in need_new]
teams_need = {}
for r in need_new:
    for s in by[r["api"]]["sides"]:
        if not s["bound"] and not s["t209"] and not other(r["league"], s["id"]): teams_need[(r["league"], s["id"])] = s["name"]
else_teams = sorted({(k.split(":")[0], v["name"], v["alias"][0][0], v["alias"][0][1]) for k, v in els.items() if v["alias"]})
''')
sub('''L.append(f"   - 按接口比赛算：像是竞彩卖的那一场 {len(like)} 场（踢完 {len(like) - like_ns}、当时没踢 {like_ns}），只是同一时段的别的比赛 {tot - len(like)} 场。")''',
    '''L.append(f"   - 按接口比赛算：和某一场竞彩比赛同开球、同比分的 {len(like)} 场（踢完 {len(like) - like_ns}、当时没踢 {like_ns}；真是那一场的最多 {len(uniq) + len(multi)} 场），其余 {tot - len(like)} 场只是同一时段的别的比赛。")''')
sub('''L.append(f"5. **要新备队名证据的：{len(need)} 场、{len(teams_need)} 支队**（{cnt(collections.Counter(k[0] for k in teams_need))}）。这些队在接口那边哪儿都没有对照，第 4 件的程序认不出来。")''',
    '''L.append(f"5. **第 4 件的规矩认得、试算名单里却没有的：{len(need_else)} 场。** 这几场各有一支队，同一个接口编号在别的联赛有生效对照（" + "、".join(f"{a} 的 {b}，{c}里是{e}" for a, b, c, e in else_teams) + f"），可试算只看库里已有的行，被这道关挡在库外的它看不见。写 T209-2 时要把挡在库外的也算进去。")
L.append(f"6. **要新备队名证据的：{len(need_new)} 场、{len(teams_need)} 支队**（{cnt(collections.Counter(k[0] for k in teams_need))}）。这些队的接口编号在哪个赛事都没有生效对照，第 4 件的规矩认不出来。")''')
sub('''L.append(f"6. 全部 {tot} 场一共涉及''', '''L.append(f"7. 全部 {tot} 场一共涉及''')
sub('''、都没有 {at['都没有']}。")''', '''、这个赛事里都没有 {at['都没有']}（其中 {len(else_teams)} 个在别的联赛有生效对照，{at['都没有'] - len(else_teams)} 个哪儿都没有）。")''')
sub('''L.append("7. 读程序推的，没跑过：''', '''L.append("8. 读程序推的，没跑过：''')
sub('''L.append("| 赛事 | 挡下 | 像是竞彩那一场 | 只是同一时段 | 背后的竞彩比赛 |")''', '''L.append("| 赛事 | 挡下 | 和竞彩比赛同开球同比分 | 只是同一时段 | 背后的竞彩比赛 |")''')
sub('''L.append("<details><summary>要新备证据的 " + str(len(need)) + " 场（竞彩比赛｜接口比赛｜两队现在的情况）</summary>")''',
    '''L.append("<details><summary>要新备证据的 " + str(len(need_new)) + " 场（竞彩比赛｜接口比赛｜两队在这个赛事里的情况）</summary>")''')
sub('''for r in sorted(need, key=lambda r: (r["league"], r["kickoff"])):''', '''for r in sorted(need_new, key=lambda r: (r["league"], r["kickoff"])):''')
open(p, "w", encoding="utf-8").write(s); print("ok")
