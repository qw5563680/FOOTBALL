"""动得最多的比赛是哪些。用法：movers279.py <real279.pkl> <库> <几场>"""
import pickle, sqlite3, sys, numpy as np
Z = pickle.load(open(sys.argv[1], "rb")); info, I = Z["info"], Z["inner"]; con = sqlite3.connect(f"file:{sys.argv[2]}?mode=ro&immutable=1", uri=True); name = dict(con.execute("select id,name from teams"))
def show(m, title):
    print("==", title); top = 100 * np.abs(I["都学"][:, 3:6] - I["都不学"][:, 3:6]).max(1); order = [i for i in np.argsort(-top) if m[i]][:int(sys.argv[3])]
    print("   动 5 个点以上", int((top[m] > 5).sum()), "场，2 个点以上", int((top[m] > 2).sum()), "场，共", int(m.sum()))
    for i in order:
        r = con.execute("select m.kickoff_utc,m.home_team_id,m.away_team_id,r.home_goals,r.away_goals from matches m left join results r on r.match_id=m.match_id where m.match_id=?", (info[i][0],)).fetchone()
        a, b = (np.round(100 * I[w][i, 3:6], 1) for w in ("都不学", "都学")); print("  ", info[i][0], info[i][1], r[0][:10], name[r[1]], f"{r[3]}:{r[4]}", name[r[2]], "不学", *a, "学", *b, "碰到几队", info[i][4])
nat = np.array([i[2] for i in info]); near = np.array([i[4] for i in info])
show(~nat & (near == 0), "别的俱乐部"); show(~nat & (near > 0), "踢过这些赛事的俱乐部"); show(nat, "国家队")
