"""Owner-approved matches whose archived row does not say what happened on the pitch."""

import json
import re
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from zucai.predict.goal_pricing.league_standings import _sources, _text, _timestamp

PATH = Path(__file__).resolve().parents[4] / "data/model/awarded_results.json"
KINDS = ("not_played", "abandoned", "overturned")
# Provider corrections never override the selected official result.
MISTAKES = ("extra_time", "unknown_90", "wrong_team", "swapped_pages")
# These two are about the score. One of their sides can be booked wrongly as well.
_SCORED = ("extra_time", "unknown_90")
_SCORE = ("home_goals", "away_goals")
_PLAYED = ("played_home_goals", "played_away_goals")
_TEXT = ("match_id", "league", "home", "away", "ruling", "approved_by", "approval_pr")
_FIELDS = {*_TEXT, *_SCORE, "kind", "kickoff_utc", "evidence", "approved_utc"}


@dataclass(frozen=True, slots=True)
class Awarded:
    match_id: str
    kind: str
    score: tuple[int, int] | None
    played: tuple[int, int] | None = None
    # Sides booked to a club that did not play, each with the name that the archive gives it.
    wrong: tuple[tuple[str, str], ...] = ()
    # Why an entry has no effect on this archive. None means that it applies.
    reason: str | None = None

    def learned(self, row):
        """What strength, form and scoring may see of this match, if anything."""
        if self.played is None:
            return None
        row = dict(row, home_goals=self.played[0], away_goals=self.played[1])
        if self.kind == "overturned":
            # The archived half-time score goes with the ruling. Extra time only comes after it.
            row.update(ht_home_goals=None, ht_away_goals=None)
        return row

    def official(self, row):
        """What standings and cup progress count."""
        if self.kind in MISTAKES:
            # Nobody ruled anything. The row chosen may be another source's, with the right score.
            return row
        return dict(row, home_goals=self.score[0], away_goals=self.score[1])


def _goals(entry, names):
    values = tuple(entry[name] for name in names)
    if any(type(n) is not int or n < 0 for n in values):
        raise ValueError(f"判罚清单比分无效：{entry['match_id']}")
    return values


def _fields(entry, kind):
    if kind == "swapped_pages":
        # Clubs and score are right. Only what one of them did is stored under the other.
        return _FIELDS - set(_SCORE)
    if kind == "wrong_team":
        # The score is right, and a match nobody played yet has none.
        return (_FIELDS - set(_SCORE)) | {"wrong_sides"}
    fields = _FIELDS.copy()
    if kind in ("overturned", "extra_time"):
        fields.update(_PLAYED)
    if kind in _SCORED and "wrong_sides" in entry:
        fields.add("wrong_sides")
    return fields


def _wrong_sides(entry):
    sides = entry.get("wrong_sides", [])
    if "wrong_sides" in entry and sides not in (["home"], ["away"], ["home", "away"]):
        raise ValueError(f"记错了队的是哪一边没写对：{entry['match_id']}")
    return tuple((side, entry[side]) for side in sides)


def _original(item):
    """Validate an archived source reference without accessing the archive."""
    return (
        isinstance(item, dict)
        and set(item) == {"path", "sha256"}
        and _text(item["path"])
        and isinstance(item["sha256"], str)
        and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) is not None
    )


def _proved(evidence, kind):
    if kind in KINDS:
        return _sources(evidence)
    return (
        isinstance(evidence, list)
        and evidence
        and all(_original(item) or _sources([item]) for item in evidence)
    )


def _entry(entry):
    kind = entry.get("kind") if isinstance(entry, dict) else None
    if kind not in (*KINDS, *MISTAKES):
        raise ValueError("判罚清单类型无效")
    if set(entry) != _fields(entry, kind):
        raise ValueError("判罚清单字段缺失或多余")
    if not all(_text(entry[name]) for name in _TEXT) or not _proved(entry["evidence"], kind):
        raise ValueError("判罚清单文字或出处无效")
    _timestamp(entry["kickoff_utc"])
    _timestamp(entry["approved_utc"])
    score = _goals(entry, _SCORE) if _SCORE[0] in entry else None
    played = _goals(entry, _PLAYED) if _PLAYED[0] in entry else None
    if played is not None and played == score:
        raise ValueError(f"两个比分不能一样：{entry['match_id']}")
    return Awarded(entry["match_id"], kind, score, played, _wrong_sides(entry))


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


def bind(entries, stored, usable=None):
    """Compare the list with the archive: `stored` has the status, score and clubs of a match.

    `usable` names the matches that would be learned. Without it that reason is not checked.
    """
    bound = []
    for entry in entries:
        status, score, clubs = stored.get(entry.match_id, (None, None, None))
        reason = None
        if status is None:
            reason = "库里没有这一场"
        elif any(clubs[side] != name for side, name in entry.wrong):
            reason = "那一边已经不是清单里写的那支队"
        elif entry.kind in ("wrong_team", "swapped_pages"):
            pass
        elif status != "finished":
            reason = "这一场不是已结束"
        elif score != entry.score:
            reason = "比分和库里不一样"
        elif usable is not None and entry.match_id not in usable:
            reason = "有一边球队没认下来，本来就不拿来学"
        bound.append(replace(entry, reason=reason))
    return tuple(bound)


def unread_pages(entries):
    """Matches whose technical pages must not be read as ninety minutes of both clubs.

    With extra time the pages count two hours, although the provider calls them ninety minutes.
    Half a page of a wrongly booked match is no better: a red card on the other side would
    read as none.
    """
    return frozenset(e.match_id for e in entries if e.reason is None and e.kind in MISTAKES)


def summary(entries):
    """What the health check records. Its comparison table reads the numbers only."""
    return dict(
        entries=len(entries),
        effective=sum(entry.reason is None for entry in entries),
        kinds={k: sum(entry.kind == k for entry in entries) for k in (*KINDS, *MISTAKES)},
        items=[dict(match=e.match_id, kind=e.kind, reason=e.reason) for e in entries],
    )
