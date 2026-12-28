"""拿主干的 zucai.daily_picks（choose、_favourite、AHEAD）把 T257 的 ④ 走一遍，和 exam_ref_v4.py 比。只读，不联网。
用法：python check_choose_v4.py <逐场概率.json> <feeds.db> <官方赛果页合并.json> <src 目录>   （要装得了 zucai 的 Python；exam_ref_v4.py 放在同一个目录）"""
import pathlib, sys
src = sys.argv.pop(4)
code = (pathlib.Path(__file__).parent / "exam_ref_v4.py").read_text(encoding="utf-8")
exec(code[: code.index("# —— 第一科")])  # 对场、竞彩日、概率、认不认识：同一段程序，不另抄
sys.path.insert(0, src)
from zucai.daily_picks import AHEAD as LINE, _favourite, choose
name = dict(con.execute("select id,name from teams"))
S = D = s1 = s2 = 0; m1 = m2 = 0.0
for d in sorted(days):
    legs = []
    for r in days[d]:
        side = _favourite(r["model"])
        if side is None or not r["known"] or round(r["model"][side] - r["price"][side], 15) < LINE: continue
        legs.append(dict(match_id=r["id"], home=name[M[r["id"]][1]], away=name[M[r["id"]][2]], model_probability=r["model"][side], single_open=r["one"], parlay_open=True, sp=r["sp"][side], won=r["res"] == side))
    legs.sort(key=lambda x: (-x["model_probability"], x["match_id"])); got = choose(legs)
    if got["single"]: x = got["single"][0]; S += 1; s1 += x["won"]; m1 += x["sp"] * x["won"]
    if got["double"]: a, b = got["double"]; D += 1; s2 += a["won"] and b["won"]; m2 += a["sp"] * b["sp"] * (a["won"] and b["won"])
print(f"choose：单关 {S} 注 中 {s1} 收回 {100*m1/S:.1f}；二串一 {D} 注 中 {s2} 收回 {100*m2/D:.1f}")
