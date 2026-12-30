"""不偷看的办法：一支球队开球前 365 天里，库里有几场它的球员出场分钟（只数以前的）。一边够 5 场、另一边一场没有的非联赛比赛，看有记录的那边以为赢几场、真赢几场。"""
import pickle, sys, sqlite3, bisect, numpy as np, pandas as pd
from collections import defaultdict
home, table, pre, db = sys.argv[1:5]
Z = np.load(f"{home}/asof.npz", allow_pickle=True); meta, L = Z["meta"], Z["league"][0::2].astype(bool); del Z
T = pickle.load(open(table, "rb")); zm = {m[0]: m for m in T["meta"]}; del T
R = sorted((r for p in range(2) for r in pickle.load(open(f"{pre}_{p}.pkl", "rb"))["months"]), key=lambda r: r["month"]); j = np.concatenate([r["rows"] for r in R]); V = {x: np.concatenate([r[x] for r in R]).astype(float) for x in R[0] if "底" in x and "不拉" in x}
c = sqlite3.connect(f"file:{db}?mode=ro", uri=True); seen = defaultdict(list)
q = """select l.team_id, m.kickoff_utc, count(*) from match_lineups l join matches m on m.match_id=l.match_id where l.role='player_stats' and l.minutes is not null group by l.match_id, l.team_id having count(*)>=11"""
for team, ko, n in c.execute(q): seen[team].append(pd.Timestamp(ko).tz_localize(None) if pd.Timestamp(ko).tzinfo is None else pd.Timestamp(ko).tz_convert(None))
for v in seen.values(): v.sort()
print("有球员分钟的球队", len(seen), "队次", sum(map(len, seen.values())))
def count(team, at):
    v = seen.get(team, []); return bisect.bisect_left(v, at) - bisect.bisect_left(v, at - pd.Timedelta(days=365))
lg = np.array([meta[i][1] for i in j]); dom = L[j]; ko = [pd.Timestamp(meta[i][2]).tz_convert(None) for i in j]
n = np.array([(count(zm[meta[i][0]][5], k), count(zm[meta[i][0]][6], k)) for i, k in zip(j, ko)]); hg = np.array([zm[meta[i][0]][3] for i in j]); ag = np.array([zm[meta[i][0]][4] for i in j])
print("列", list(V)); B = V["底：考的那场没有名单（非联赛自己学）｜不拉"]
for lo, word in ((5, "一边够 5 场、另一边 0 场"), (1, "一边有、另一边 0 场")):
    hs, as_ = (n[:, 0] >= lo) & (n[:, 1] == 0), (n[:, 1] >= lo) & (n[:, 0] == 0)
    for name, m in (("非联赛", ~dom), ("联赛", dom)) + tuple((x, ~dom & (lg == x)) for x in pd.Series(lg[(hs | as_) & ~dom]).value_counts().index[:9]):
        H, A = m & hs, m & as_
        if H.sum() + A.sum() < 15: continue
        sd = lambda p: np.sqrt((p * (1 - p)).sum())
        print(f"{word}｜{name}：有记录的是主队 {H.sum()} 场，以为主胜 {B[H, 3].sum():.1f}（±{sd(B[H, 3]):.1f}）真 {(hg > ag)[H].sum()}；有记录的是客队 {A.sum()} 场，以为主胜 {B[A, 3].sum():.1f}（±{sd(B[A, 3]):.1f}）真 {(hg > ag)[A].sum()}；真进球 有记录的 {np.concatenate((hg[H], ag[A])).mean():.2f} 没记录的 {np.concatenate((ag[H], hg[A])).mean():.2f}")
