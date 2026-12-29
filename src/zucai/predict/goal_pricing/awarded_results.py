"""Owner-approved matches whose archived score was ruled or never played to the end."""

import json
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from zucai.predict.goal_pricing.league_standings import _sources, _text, _timestamp

PATH = Path(__file__).resolve().parents[4] / "data/model/awarded_results.json"
KINDS = ("not_played", "abandoned", "overturned")
_SCORE = ("home_goals", "away_goals")
_PLAYED = ("played_home_goals", "played_away_goals")
_TEXT = ("match_id", "league", "home", "away", "ruling", "approved_by", "approval_pr")
_FIELDS = {*_TEXT, *_SCORE, "kind", "kickoff_utc", "evidence", "approved_utc"}


@dataclass(frozen=True, slots=True)
class Awarded:
    match_id: str
    kind: str
    score: tuple[int, int]
    played: tuple[int, int] | None = None
    # Why an entry has no effect on this archive. None means that it applies.
    reason: str | None = None

    def learned(self, row):
        """What strength, form and scoring may see of this match, if anything."""
        if self.kind != "overturned":
            return None
        half = dict(ht_home_goals=None, ht_away_goals=None)
        return dict(row, home_goals=self.played[0], away_goals=self.played[1], **half)

    def official(self, row):
        """What standings and cup progress count."""
        return dict(row, home_goals=self.score[0], away_goals=self.score[1])


def _goals(entry, names):
    values = tuple(entry[name] for name in names)
    if any(type(n) is not int or n < 0 for n in values):
        raise ValueError(f"判罚清单比分无效：{entry['match_id']}")
    return values


def _entry(entry):
    kind = entry.get("kind") if isinstance(entry, dict) else None
    if kind not in KINDS:
        raise ValueError("判罚清单类型无效")
    if set(entry) != _FIELDS | (set(_PLAYED) if kind == "overturned" else set()):
        raise ValueError("判罚清单字段缺失或多余")
    if not all(_text(entry[name]) for name in _TEXT) or not _sources(entry["evidence"]):
        raise ValueError("判罚清单文字或出处无效")
    _timestamp(entry["kickoff_utc"])
    _timestamp(entry["approved_utc"])
    score = _goals(entry, _SCORE)
    played = _goals(entry, _PLAYED) if kind == "overturned" else None
    if played == score:
        raise ValueError(f"踢完改判的两个比分不能一样：{entry['match_id']}")
    return Awarded(entry["match_id"], kind, score, played)


def read_awarded_results(path=None):
    value = json.loads(Path(path or PATH).read_bytes())
    if (
        not isinstance(value, dict)
        or set(value) != {"schema_version", "matches"}
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or not isinstance(value["matches"], list)
    ):
        raise ValueError("判罚清单版本或结构无效")
    entries = [_entry(item) for item in value["matches"]]
    repeated = [key for key, n in Counter(item.match_id for item in entries).items() if n > 1]
    if repeated:
        raise ValueError(f"判罚清单同一场写了两遍：{repeated}")
    return tuple(entries)


def bind(entries, stored, usable):
    """Compare the list with the archive: `stored` maps a match to its status and score."""
    bound = []
    for entry in entries:
        status, score = stored.get(entry.match_id, (None, None))
        reason = None
        if status is None:
            reason = "库里没有这一场"
        elif status != "finished":
            reason = "这一场不是已结束"
        elif score != entry.score:
            reason = "比分和库里不一样"
        elif entry.match_id not in usable:
            reason = "有一边球队没认下来，本来就不拿来学"
        bound.append(replace(entry, reason=reason))
    return tuple(bound)


def summary(entries):
    """What the health check records. Its comparison table reads the numbers only."""
    return dict(
        entries=len(entries),
        effective=sum(entry.reason is None for entry in entries),
        kinds={kind: sum(entry.kind == kind for entry in entries) for kind in KINDS},
        items=[dict(match=e.match_id, kind=e.kind, reason=e.reason) for e in entries],
    )
