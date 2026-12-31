"""把国家队的老比赛行取出来存下（只取一次）：natrows.py <库> <games.json> <出口.pkl> <编号,… 或 0>。截点 2025-08-01 以前踢完的才要。"""
import json, pickle, sys, time
import pandas as pd
from overlay import corpus, extras
from zucai.national_team_scope import senior_competitions
from zucai.predict.base import utc
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.t164_context import full_history
db, games, out = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8")), sys.argv[3]; codes = {int(x) for x in sys.argv[4].split(",")}
t0 = time.time(); rows, results, teams, skipped, own = extras(db, games, codes); c = corpus(db, rows, results, teams); print("读", round(time.time() - t0), flush=True)
national = set(senior_competitions().values()) | {r[2] for r in rows} | {"国际赛", "麒麟杯"} | set("奥运男足 亚洲杯23 奥运女足 世界杯20 欧锦赛21 女亚洲杯 亚运男足 U20亚洲杯 亚运女足 女东亚锦".split())
last = utc("2025-08-01T00:00:00Z")
full = full_history(c, last, neutral_venues=NeutralVenues.read(), captured_training_only=False); print("全部", len(full), round(time.time() - t0), flush=True)
keep = [r for r in full if r["league"] in national]; print("国家队", len(keep), sorted({r["league"] for r in keep}))
print({k: (v if not isinstance(v, dict) else list(v)[:8]) for k, v in keep[-1].items()})
pickle.dump((keep, {r[0] for r in rows}, own), open(out, "wb")); print("完", round(time.time() - t0))
