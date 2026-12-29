"""同 edges.py，只是先在内存里把「临时名字的队」并到同一个接口编号的正式队上（估一估队名装好以后的样子；只在内存里，什么都不写）。
用法：edges_merged.py <mini.py 所在目录> <仓库> <数据提交> <截点> <从哪天起> <出口.json>"""
import collections, json, re, runpy, sys
sys.path.append(sys.argv[1])
import mini
real = mini.build
def build(repo, sha):
    engine = real(repo, sha); raw = engine.raw_connection().driver_connection
    formal, provisional = collections.defaultdict(set), {}
    for i, name, aliases in raw.execute("select id, name, aliases from teams"):
        if m := re.fullmatch(r"apif:team:(\d+)", name): provisional[int(m[1])] = i; continue
        for a in json.loads(aliases or "[]"):
            if m := re.fullmatch(r"(?:t209:)?apif:[^:]+:team:(\d+)", a): formal[int(m[1])].add(i)
    moves = [(next(iter(formal[n])), i) for n, i in provisional.items() if len(formal.get(n, ())) == 1]
    for column in ("home_team_id", "away_team_id"): raw.executemany(f"update matches set {column}=? where {column}=?", moves)
    raw.commit(); print("临时队", len(provisional), "并掉", len(moves), "一个编号两支正式队", sum(len(v) > 1 for v in formal.values())); return engine
mini.build = build
sys.argv[0] = sys.argv[0].replace("edges_merged.py", "edges.py"); runpy.run_path(sys.argv[0], run_name="__main__")
