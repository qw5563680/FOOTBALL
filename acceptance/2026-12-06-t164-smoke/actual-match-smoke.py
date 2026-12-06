import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from time import monotonic

from sqlalchemy.orm import Session

from zucai.predict.base import utc
from zucai.predict.goal_pricing.absence_replay import BASELINE
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.predict.goal_pricing.replay import _read_session
from zucai.predict.goal_pricing.t164_context import prepare_fold
from zucai.predict.goal_pricing.t164_model import Trial

clock = monotonic()
def log(message):
    print(f"{monotonic() - clock:.3f}s {message}", flush=True)

db = Path("/dev/shm/t164-input/restored/feeds.db")
original = Path("/tmp/t164-daily-evidence/archive/forecasts/2026-12-06/47605280379-1/goal_pricing.json")
known = json.loads(original.read_bytes())
cutoff = utc(known["as_of_utc"])
legacy = known["absence_variant"]["predictions"]
log(f"Identifying a true pregame fixture at frozen cutoff {cutoff}")
corpus = load_corpus(db, with_absences=True)
log(f"Loaded {len(corpus._fixtures)} fixture identities")
zones = read_league_zones()
engine = _read_session(db)
with Session(engine) as session:
    schedule = MotivationSchedule(corpus._fixtures, zones, read_schedule_rounds(session))
engine.dispose()
fixture_id = next(
    row["match_id"]
    for row in legacy
    if row["status"] == "predicted"
    and (fixture := corpus.fixture(row["match_id"])) is not None
    and utc(fixture["kickoff_utc"]) > cutoff
)
trial = Trial("t164-b", 6, False, 0, "both", "lineup", 3)
fold = prepare_fold(corpus, cutoff, parameters=BASELINE, schedule=schedule, zones=zones, database=db)
log(f"Prepared {len(fold.history)} training fixtures available at cutoff")
targets = fold.targets([corpus.fixture(fixture_id)])
predicted, = fold.fold.predict(trial, targets)
for market, values in predicted["probabilities"].items():
    assert values and abs(sum(values.values()) - 1) < 1e-6, market
document = {
    "mode": "actual_frozen_match_developer_smoke_preselection",
    "code": "3352c3e125e061d9ddefa1c6648350813036d1c6",
    "data": "a5e8d8bdfb42581cba960bd9bf2fa9bf008533dd",
    "database_sha256": hashlib.file_digest(db.open("rb"), "sha256").hexdigest(),
    "published_reference_sha256": hashlib.file_digest(original.open("rb"), "sha256").hexdigest(),
    "target": {key: str(value) for key, value in corpus.fixture(fixture_id).items()},
    "cutoff_utc": cutoff.isoformat(),
    "trial": asdict(trial),
    "parameters": asdict(BASELINE),
    "training_matches": len(fold.history),
    "prediction": predicted,
    "wall_seconds": monotonic() - clock,
}
path = Path("/workspace/work/t164-stage3/actual-match-smoke.json")
with path.open("x", encoding="utf8") as file:
    json.dump(document, file, ensure_ascii=False, allow_nan=False, indent=2)
    file.write("\n")
log(f"Wrote {fixture_id} with single normalized score matrix and four markets")
