import sys
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
old = '''L.append(f"5. **第 4 件的规矩认得、试算名单里却没有的：{len(need_else)} 场。** 这几场各有一支队，同一个接口编号在别的联赛有生效对照（" + "、".join(f"{a} 的 {b}，{c}里是{e}" for a, b, c, e in else_teams) + f"），可试算只看库里已有的行，被这道关挡在库外的它看不见。写 T209-2 时要把挡在库外的也算进去。")'''
new = '''L.append(f"5. **第 4 件的规矩认得、试算名单里却没有的：{len(need_else)} 场。** 这 {len(need_else)} 场各有一支队，同一个接口编号在别的联赛有生效对照。全部 {tot} 场里这样的队有 {len(else_teams)} 支（" + "、".join(f"{a}的 {b}〔{c}里是{e}〕" for a, b, c, e in else_teams) + f"）。试算只看库里已有的行，被这道关挡在库外的它看不见；写 T209-2 时要把挡在库外的也算进去。")'''
assert s.count(old) == 1; open(p, "w", encoding="utf-8").write(s.replace(old, new)); print("ok")
