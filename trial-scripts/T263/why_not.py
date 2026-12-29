"""拼不通的场卡在哪一步，按年数。只读，断网。用法：why_not.py <库>"""
import collections, sys, time
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.predict.goal_pricing.t263_on_pitch import NOBODY, PitchHistory, cut_stints
db, cutoff = Path(sys.argv[1]), utc("2026-12-10T00:00:00Z"); t0 = time.time()
corpus = load_corpus(db, with_absences=False); players = PlayerHistory.read(db, with_absences=False, full_metrics=True)
rows = corpus.view(cutoff, with_schedule=False, extended_technical=True, metric_profile=FULL_METRIC_PROFILE); print(len(rows), round(time.time() - t0), "秒", flush=True)
pitch = PitchHistory(corpus, players); why = collections.defaultdict(collections.Counter); samples = collections.defaultdict(list); lg = collections.defaultdict(collections.Counter)
def reason(page, starters, score):
    if not page.timed: return "事件没有分钟"
    if any(len(set(xi)) == 0 for xi in starters): return "没有首发"
    if any(len(set(xi)) != 11 for xi in starters): return "首发不是十一个"
    goals = tuple(sum(s == i for _, s in page.goals) for i in (0, 1))
    if goals != tuple(score): return "进球少于比分" if sum(goals) < sum(score) else "进球多于比分" if sum(goals) > sum(score) else "进球两边对调"
    on = [set(xi) for xi in starters]
    for minute, side, off, new in page.changes:
        xi = on[side]
        if new == NOBODY: xi.discard(off); continue
        if off is None and new is None: return "换人两头没编号"
        if new is None: return "换人缺上场的编号"
        if off is None: return "换人缺下场的编号"
        if off in xi and new not in xi: xi.remove(off); xi.add(new)
        elif new in xi and off not in xi: xi.remove(new); xi.add(off)
        elif off in xi and new in xi: return "换上的人已经在场"
        else: return "两个人都不在场"
    return "拼得通"
for row in rows:
    members = players._members(row, cutoff); page = pitch.page(members, cutoff)
    if page is None: continue
    teams = players._match_data(members, row["kickoff_utc"], cutoff).teams; starters = tuple(m.starters for _, _, m in teams); score = row["home_goals"], row["away_goals"]
    r = reason(page, starters, score); y = row["kickoff_utc"].year
    assert (r == "拼得通") == (cut_stints(page, starters, score) is not None), row["match_id"]
    why[r][y] += 1; lg[r][row["league"]] += 1
    if y >= 2025 and len(samples[r]) < 400: samples[r].append((row["match_id"], row["league"], str(row["kickoff_utc"])[:10], score, page.goals, [len(x) for x in starters]))
years = sorted({y for c in why.values() for y in c}); print("原因", *years, sep="\t")
for r, c in sorted(why.items(), key=lambda x: -sum(x[1].values())): print(r, *(c[y] for y in years), sum(c.values()), sep="\t")
for r in why:
    if r != "拼得通": print(r, lg[r].most_common(12), samples[r][:3])
print(round(time.time() - t0), "秒")
