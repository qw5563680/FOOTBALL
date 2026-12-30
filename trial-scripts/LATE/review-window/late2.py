"""照经理那边的摆法再量一遍：没有 T263-1 那五样，只有主干现在的两格首发；考的那场赛前没有名单（底），和两道门都打开、真首发喂进去比。
用法（PYTHONPATH=src，和 stack6.py 放一起）：late2.py <放 asof.npz、base_q268.pkl 的目录> <table_real.pkl> <第几份> <共几份> <输出>"""
import sys
from pathlib import Path
here = Path(__file__).resolve().parent
SRC = (here / "late.py").read_text(encoding="utf-8").split("train_, exam_, bound = columns(1, [0, 1], 3)")[0]
if not (here / "stack6.py").exists(): SRC = SRC.replace('here = Path(__file__).resolve().parent', 'here = Path(__file__).resolve().parent / "give"')
exec(compile(SRC, "late 前半", "exec"))
SIX = at("absence_own_known", "absence_other_known", "lineup_own_known", "lineup_other_known", "expected_own_attack", "expected_other_defense")
def six(F, rows=None):
    G = np.zeros_like(F); G[:, SIX] = F[:, SIX]
    if rows is not None: G[~rows] = 0
    return G
train_, exam_, bound = columns(1, [0, 1], 3); res = []; every = np.ones(n, bool); T = swap(P, every, True); T2 = swap(P, every, False)
with threadpool_limits(limits=1):
    for i, Mth in enumerate(pd.date_range("2024-01-01", "2025-07-01", freq="MS")):
        if i % parts != part: continue
        t = time.time(); B = BASE[str(Mth)[:10]]; X = spread_out(B); lo = np.datetime64(Mth); hi = np.datetime64(Mth + pd.offsets.MonthBegin(1)); test = (ko >= lo) & (ko < hi); before = (ko < lo) & np.isfinite(X["offset"])
        W = np.exp2(-((lo - ko) / np.timedelta64(1, "D")) / 730); g = goals[test[::2]]; d, rho = B["spread"]; level = X["level"][test].reshape(-1, 2)
        # 名字: (训练用的, 出预测用的)
        SET = {"底：考的那场没有名单": (six(P), six(P, before)), "猜的，考的那场也有名单": (six(P), six(P)), "真的，照猜的学": (six(P), six(T)), "真的，学只用有名单的真首发": (six(T2), six(T)), "真的，学也用真的": (six(T), six(T))}
        row = dict(month=str(Mth)[:7], rows=np.flatnonzero(test[::2]), has=has[test].reshape(-1, 2), listed=known[test].reshape(-1, 2), same=same[test].reshape(-1, 2), real_minutes=M["real"][0][test].reshape(-1, 2), guess_minutes=M["guess"][0][test].reshape(-1, 2), coef={}, own={})
        for name, (S, E) in SET.items():
            width = train_.shape[1]; cell = np.array(lent14, int); rate = np.full(n, np.nan); lent = None; tr_all, ex_all = np.column_stack((train_, S)).astype(float), np.column_stack((exam_, E)).astype(float)
            for borrow in (True, False):
                for dom in (True, False):
                    if dom and not borrow: continue
                    a, b = before & (L == dom), test & (L == dom); G, H, plus_a, plus_b = tr_all[a], ex_all[b], 0.0, 0.0
                    if not dom and borrow:
                        plus_a, plus_b = G[:, width + cell] @ lent, H[:, width + cell] @ lent; G = G.copy(); H = H.copy(); G[:, width + cell] = 0; H[:, width + cell] = 0
                    c = _fit_correction(G, truth[a], W[a], X["offset"][a] + plus_a, X["strength"][a], A["shortage"][a], variant="t157-b", league=dom, ratio_columns=bound, form_columns=2 * bound, positive_tail=TAIL).slopes
                    if dom: league_rate = X["offset"][b] + H @ c; lent = c[width + cell].copy(); row["coef"][name] = c[width:].copy()
                    else:
                        rate = np.full(n, np.nan); rate[test & L] = league_rate; rate[b] = X["offset"][b] + plus_b + H @ c; tag = "" if borrow else "（非联赛自己学）"
                        if not borrow: row["own"][name] = c[width:].copy()
                        for way, spread in (("照旧拉", d), ("不拉", 1)): row[f"{name}{tag}｜{way}"] = losses(rate[test].reshape(-1, 2), level, spread, rho, g)[0].astype(np.float32)
        res.append(row); pickle.dump(dict(names=names, months=res), open(out, "wb")); f = lambda c: np.round(np.asarray(c)[at("expected_own_attack", "expected_other_defense")], 3).tolist()
        print(row["month"], int(test.sum() // 2), "两边都有真首发", int(row["has"].all(1).sum()), "｜照猜的学：联赛", f(row["coef"]["底：考的那场没有名单"]), "非联赛", f(row["own"]["底：考的那场没有名单"]), "｜学只用有名单的真首发", f(row["coef"]["真的，学只用有名单的真首发"]), f(row["own"]["真的，学只用有名单的真首发"]), "｜学也用真的", f(row["coef"]["真的，学也用真的"]), f(row["own"]["真的，学也用真的"]), round(time.time() - t), "秒", flush=True)
