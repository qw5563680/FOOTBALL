"""四样各占多少内存、多少秒；再拿一个月的真实拟合看各项力度（只看系数，不看成绩）。用法：try_mem.py <库> <参数文件> <周一,…>"""
import gc, json, os, sys, time
from pathlib import Path
t0 = time.time()
from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.predict.goal_pricing.t263_on_pitch import PitchHistory
def now():
    gc.collect()
    return round(int(open("/proc/self/statm").read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20)
db, cutoff = Path(sys.argv[1]), utc("2026-12-10T00:00:00Z")
corpus = load_corpus(db, with_absences=False); players = PlayerHistory.read(db, with_absences=False, full_metrics=True)
rows = corpus.view(cutoff, with_schedule=False, extended_technical=True, metric_profile=FULL_METRIC_PROFILE); print("底", now(), "MB", round(time.time() - t0), "秒", flush=True)
pitch = PitchHistory(corpus, players); members = [(row, players._members(row, cutoff)) for row in rows]
t = time.time(); [players._match_data(m, row["kickoff_utc"], cutoff) for row, m in members]; print("球员整页（本来就要读）", now(), "MB", round(time.time() - t, 1), "秒", flush=True)
t = time.time(); pages = [(row, m, pitch.page(m, cutoff)) for row, m in members]; print("事件页", now(), "MB", round(time.time() - t, 1), "秒", len([1 for x in pages if x[2]]), flush=True)
t = time.time(); games = [pitch.game(row, m, page, cutoff) for row, m, page in pages if page]; print("切段", now(), "MB", round(time.time() - t, 1), "秒", len([1 for g in games if g]), flush=True)
