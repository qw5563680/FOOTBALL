"""Validate owner-approved SFC notice identities without fetching their evidence."""

import json
import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from sqlalchemy import or_, select

from zucai.models import ApifFixtureIndex, Match, Team
from zucai.national_team_scope import classified_senior_leagues, jc_national_competitions
from zucai.sources.apif_aliases import (
    binding_scope_allows,
    valid_identity_category,
    validate_approvals,
)
from zucai.sources.football_data import CONFIG_ROOT
from zucai.sources.sfc_official import _DETAIL_PATH
from zucai.sources.sporttery_aliases import NATIONAL_TEAM_COMPETITIONS
from zucai.sources.teams import normalize_team

PATH = CONFIG_ROOT / "identity_reviews/t175-sfc-notice-approvals.json"
RENAMED_PREFIX = "apif:sfc-notice-renamed:team:"
_PROPOSAL_FIELDS = {"provider_team_id", "league", "canonical", "evidence", "evidence_sha256"}
_APPROVAL_FIELDS = {"status", "approved_by", "approved_utc", "approval_pr"}
_EVIDENCE_FIELDS = {
    "issue_no",
    "seq",
    "side",
    "listed_name",
    "provider_listed_team_id",
    "match_id",
    "kickoff_utc",
    "home_team_id",
    "away_team_id",
    "opponent",
    "opponent_provider_team_id",
    "data_commit",
    "files",
    "notice_url",
    "notice_sha256",
    "notice_name",
    "provider_team_id",
    "league",
    "observed_utc",
}
_WITNESS_FIELDS = {"issue_no", "seq", "side", "official_name", "match_id", "sfc_state"}


def _text(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def _number(value):
    return isinstance(value, str) and re.fullmatch(r"[1-9][0-9]*", value) is not None


def _hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _utc(value):
    if not _text(value):
        raise ValueError("T175 时间须为带偏移的 UTC 时间")
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("T175 时间须为带偏移的 UTC 时间") from None
    if instant.utcoffset() != timedelta(0):
        raise ValueError("T175 时间须为带偏移的 UTC 时间")
    return instant


def notice_url_allowed(value):
    if not _text(value):
        return False
    try:
        parsed = urlsplit(value)
        return (
            parsed.scheme == "https"
            and parsed.hostname in _DETAIL_PATH
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
            and re.fullmatch(_DETAIL_PATH[parsed.hostname], parsed.path) is not None
        )
    except ValueError:
        return False


def evidence_digest(evidence):
    """Bind the complete proposal evidence to its compact, sorted UTF-8 JSON bytes."""
    try:
        raw = json.dumps(
            evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as exc:
        raise ValueError("T175 提案证据不是有效 JSON") from exc
    return sha256(raw).hexdigest()


def national_league(league):
    return league in (
        NATIONAL_TEAM_COMPETITIONS | classified_senior_leagues() | jc_national_competitions()
    )


def _validate_evidence(evidence):
    if (
        not isinstance(evidence, dict)
        or not _EVIDENCE_FIELDS <= evidence.keys()
        or set(evidence) - _EVIDENCE_FIELDS - {"opponent_notice_witness"}
    ):
        raise ValueError("T175 提案证据字段无效")
    if (
        not isinstance(evidence["issue_no"], str)
        or re.fullmatch(r"[0-9]{5}", evidence["issue_no"]) is None
        or type(evidence["seq"]) is not int
        or not 1 <= evidence["seq"] <= 14
        or not isinstance(evidence["side"], str)
        or evidence["side"] not in {"home", "away"}
        or any(
            not _number(evidence[key])
            for key in ("provider_team_id", "provider_listed_team_id", "opponent_provider_team_id")
        )
        or evidence["provider_team_id"] == evidence["opponent_provider_team_id"]
        or any(
            not _text(evidence[key]) for key in ("listed_name", "notice_name", "opponent", "league")
        )
        or not isinstance(evidence["match_id"], str)
        or re.fullmatch(r"apif:[1-9][0-9]*", evidence["match_id"]) is None
        or any(
            type(evidence[key]) is not int or evidence[key] <= 0
            for key in ("home_team_id", "away_team_id")
        )
        or evidence["home_team_id"] == evidence["away_team_id"]
        or not isinstance(evidence["data_commit"], str)
        or re.fullmatch(r"[0-9a-f]{40}", evidence["data_commit"]) is None
        or not _hash(evidence["notice_sha256"])
        or not notice_url_allowed(evidence["notice_url"])
    ):
        raise ValueError("T175 提案的场次、球队、通知或提交证据无效")
    _utc(evidence["kickoff_utc"])
    _utc(evidence["observed_utc"])
    files = evidence["files"]
    required = {
        f"state/sfc/{evidence['issue_no']}.json",
        "state/matches.jsonl",
        "state/teams.jsonl",
    }
    if not isinstance(files, dict) or not required <= files.keys():
        raise ValueError("T175 证据须引用同一提交的期次、比赛和球队文件")
    for name, digest in files.items():
        if (
            not isinstance(name, str)
            or not name.startswith("state/")
            or "\\" in name
            or any(part in {"", ".", ".."} for part in name.split("/"))
            or PurePosixPath(name).suffix not in {".json", ".jsonl"}
            or not _hash(digest)
        ):
            raise ValueError("T175 证据文件路径或 SHA256 无效")
    witness = evidence.get("opponent_notice_witness")
    if witness is not None and (
        not isinstance(witness, dict)
        or set(witness) != _WITNESS_FIELDS
        or not isinstance(witness["issue_no"], str)
        or re.fullmatch(r"[0-9]{5}", witness["issue_no"]) is None
        or witness["issue_no"] >= evidence["issue_no"]
        or type(witness["seq"]) is not int
        or not 1 <= witness["seq"] <= 14
        or not isinstance(witness["side"], str)
        or witness["side"] not in {"home", "away"}
        or not _text(witness["official_name"])
        or not _text(witness["match_id"])
        or re.fullmatch(r"(?:jc|fd|fdorg|apif):[^\s]+", witness["match_id"]) is None
        or witness["sfc_state"] != f"state/sfc/{witness['issue_no']}.json"
        or witness["sfc_state"] not in files
    ):
        raise ValueError("T175 对手的既有体彩通知旁证无效")


def _validate_decision(decision):
    if not isinstance(decision, dict) or set(decision) != _PROPOSAL_FIELDS | _APPROVAL_FIELDS:
        raise ValueError("T175 批准记录字段无效")
    evidence = decision["evidence"]
    _validate_evidence(evidence)
    canonical = decision["canonical"]
    if (
        not _number(decision["provider_team_id"])
        or not _text(decision["league"])
        or not _text(canonical)
        or canonical.casefold().startswith(("apif:", "fdorg:", "jc:", "fd:", "c500:"))
        or canonical != evidence["notice_name"]
        or decision["provider_team_id"] != evidence["provider_team_id"]
        or decision["league"] != evidence["league"]
        or not _hash(decision["evidence_sha256"])
        or decision["evidence_sha256"] != evidence_digest(evidence)
        or decision["status"] != "approved"
        or decision["approved_by"] != "qw5563680"
    ):
        raise ValueError("T175 规范名、提案指纹或所有者批准不一致")
    normalize_team(canonical)
    validate_approvals(
        {decision["league"]: {decision["provider_team_id"]: decision}}, require_metadata=True
    )
    approved = _utc(decision["approved_utc"])
    if approved < _utc(evidence["observed_utc"]) or approved > datetime.now(UTC):
        raise ValueError("T175 批准时间不得早于证据观察或晚于当前时间")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("T175 批准文件含重复 JSON 字段")
        result[key] = value
    return result


def load_approvals(path=None):
    """Load complete signed decisions; historical Git bytes are checked in review."""
    try:
        document = json.loads(Path(path or PATH).read_bytes(), object_pairs_hook=_unique_object)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("T175 批准文件不可读") from exc
    if (
        not isinstance(document, dict)
        or set(document) != {"version", "decisions"}
        or type(document["version"]) is not int
        or document["version"] != 1
        or not isinstance(document["decisions"], list)
    ):
        raise ValueError("T175 批准文件结构无效")
    approvals, names = {}, {}
    for decision in document["decisions"]:
        _validate_decision(decision)
        key = decision["league"], decision["provider_team_id"]
        if key in approvals:
            raise ValueError("T175 同赛事同接口编号有重复批准")
        previous = names.setdefault(decision["provider_team_id"], decision["canonical"])
        if previous != decision["canonical"]:
            raise ValueError("T175 同一接口编号的通知名不一致")
        approvals[key] = decision
    return approvals


def _matching_entry(entry, decision):
    return (
        isinstance(entry, dict)
        and entry.get("t175_evidence_sha256") == decision["evidence_sha256"]
        and all(entry.get(key) == decision[key] for key in {"canonical", *_APPROVAL_FIELDS})
    )


def approved_binding(approvals, league, key, entry):
    """Return the decision authorizing exactly this scoped formal APIF binding."""
    decision = approvals.get((league, str(key)))
    if decision is None:
        raise ValueError("缺少同赛事同接口编号的 T175 所有者批准")
    _validate_decision(decision)
    scope = entry.get("binding_scope") if isinstance(entry, dict) else None
    if (
        decision["league"] != league
        or decision["provider_team_id"] != str(key)
        or not _matching_entry(entry, decision)
        or not isinstance(scope, dict)
        or scope.get("leagues") != [league]
        or not valid_identity_category(scope.get("category"))
        or not scope["category"].startswith("club/")
        or national_league(league)
        or not binding_scope_allows(entry, league, kickoff_utc=decision["evidence"]["kickoff_utc"])
    ):
        raise ValueError("T175 接口绑定与批准记录或单赛事俱乐部范围不一致")
    return decision


def approved_short_name(approvals, league, provider_id, entry):
    """Validate a 500.com printed name against its exact approved notice proof."""
    matches = [
        decision
        for (scope, _), decision in approvals.items()
        if scope == league
        and decision["evidence"]["provider_listed_team_id"] == str(provider_id)
        and _matching_entry(entry, decision)
        and entry.get("label") == decision["evidence"]["listed_name"]
    ]
    if len(matches) != 1:
        raise ValueError("T175 胜负彩简称与同赛事提案和所有者批准不一致")
    _validate_decision(matches[0])
    return matches[0]


def _same_time(left, right):
    try:
        return _utc(left) == _utc(right)
    except ValueError:
        return False


def _number_owners(session, teams, key, team, canonical):
    """Check the global provider number before applying its league-local approval."""
    provisional, marker = f"apif:team:{key}", f"{RENAMED_PREFIX}{key}"
    normalized = normalize_team(canonical).casefold()
    for row in session.scalars(select(Team)):
        for label in (row.name, *(row.aliases or ())):
            binding = re.fullmatch(r"apif:(.+):team:([1-9][0-9]*)", label)
            owns_number = label in {provisional, marker} or (
                binding is not None and binding[2] == key
            )
            if row.id != team.id and (
                owns_number or normalize_team(label).casefold() == normalized
            ):
                raise ValueError("T175 通知名或接口编号已由其他球队占用")
    for entries in teams.aliases.values():
        candidate = entries.get(key) if isinstance(entries, dict) else None
        if isinstance(candidate, dict) and candidate.get("status") in {"approved", "auto_verified"}:
            if normalize_team(candidate.get("canonical", "")).casefold() != normalized:
                raise ValueError("T175 接口编号在其他赛事已批准给不同球队")
    for index in session.scalars(
        select(ApifFixtureIndex).where(
            or_(
                ApifFixtureIndex.home_provider_id == int(key),
                ApifFixtureIndex.away_provider_id == int(key),
                ApifFixtureIndex.home_team_id == team.id,
                ApifFixtureIndex.away_team_id == team.id,
            )
        )
    ):
        for side in ("home", "away"):
            provider = getattr(index, f"{side}_provider_id")
            owner = getattr(index, f"{side}_team_id")
            if (provider == int(key)) != (owner == team.id):
                raise ValueError("T175 接口编号与存量比赛索引的球队行冲突")


def validate_current(session, teams, key, decision, team, *, renamed=False):
    """Recheck apply-time DB facts, or recognize the same already-renamed row."""
    key = str(key)
    league = decision.get("league")
    evidence = decision["evidence"]
    own_id = evidence[f"{evidence['side']}_team_id"]
    if team is None or team.id != own_id or session.get(Team, own_id) is not team:
        raise ValueError("T175 临时球队行与批准证据不同")
    binding, marker = f"apif:{league}:team:{key}", f"{RENAMED_PREFIX}{key}"
    if renamed:
        if team.name != decision["canonical"] or not {binding, marker} <= set(team.aliases or ()):
            raise ValueError("T175 已定名球队的行、标记或本赛事绑定不一致")
    elif team.name != f"apif:team:{key}" or team.aliases:
        raise ValueError("T175 临时身份名称或 aliases 冲突")
    _number_owners(session, teams, key, team, decision["canonical"])
    if renamed:
        return
    if (
        session.scalar(
            select(Match.match_id)
            .where(
                Match.source != "apif",
                or_(Match.home_team_id == team.id, Match.away_team_id == team.id),
            )
            .limit(1)
        )
        is not None
    ):
        raise ValueError("T175 临时身份被非 APIF 比赛引用")
    game = session.get(Match, evidence["match_id"])
    if (
        game is None
        or game.source != "apif"
        or game.status == "cancelled"
        or game.league != league
        or not _same_time(game.kickoff_utc, evidence["kickoff_utc"])
        or game.home_team_id != evidence["home_team_id"]
        or game.away_team_id != evidence["away_team_id"]
    ):
        raise ValueError("T175 证据比赛的赛事、开球或主客球队已变化")
    opposite = "away" if evidence["side"] == "home" else "home"
    if (
        session.scalar(
            select(Match.match_id)
            .where(
                Match.source == "apif",
                Match.league == league,
                Match.kickoff_utc == evidence["kickoff_utc"],
                getattr(Match, f"{opposite}_team_id") == evidence[f"{opposite}_team_id"],
                Match.match_id != game.match_id,
            )
            .limit(1)
        )
        is not None
    ):
        raise ValueError("T175 当前同赛事、开球及对手位置已有多场接口候选")
    opponent = session.get(Team, evidence[f"{opposite}_team_id"])
    opponent_key = evidence["opponent_provider_team_id"]
    prefix = f"apif:{league}:team:"
    opponent_binding = prefix + opponent_key
    if (
        opponent is None
        or normalize_team(opponent.name).casefold()
        != normalize_team(evidence["opponent"]).casefold()
        or opponent.name.casefold().startswith(("apif:", "fd:", "fdorg:", "jc:", "c500:"))
        or {alias for alias in opponent.aliases if alias.startswith(prefix)} != {opponent_binding}
        or teams.one(opponent_binding) is not opponent
    ):
        raise ValueError("T175 证据对手不再是本赛事已绑定的正式球队")
    opposite_entry = teams.aliases.get(league, {}).get(opponent_key)
    if opposite_entry is not None and (
        opposite_entry.get("status") not in {"approved", "auto_verified"}
        or normalize_team(opposite_entry.get("canonical", "")).casefold()
        != normalize_team(opponent.name).casefold()
        or not binding_scope_allows(opposite_entry, league, kickoff_utc=game.kickoff_utc)
    ):
        raise ValueError("T175 证据对手的本赛事批准与当前绑定冲突")
