"""Prepare owner-reviewable club names from fixed SFC notices and APIF fixtures."""

import argparse
import json
import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

from zucai.sfc_club_names import club_name
from zucai.sfc_league_names import league_key
from zucai.sfc_notice_approvals import evidence_digest, national_league, notice_url_allowed
from zucai.sfc_sequence import _instant
from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
from zucai.sources.sporttery import BEIJING
from zucai.sources.teams import normalize_team

TEAM_FILE = "state/teams.jsonl"
MATCH_FILE = "state/matches.jsonl"
SFC_FILE = re.compile(r"state/sfc/([0-9]{5})\.json")
_ID = re.compile(r"[1-9][0-9]*")
_APIF_MATCH = re.compile(r"apif:[1-9][0-9]*")
_TEMPORARY = re.compile(r"apif:team:([1-9][0-9]*)")
_BINDING = re.compile(r"apif:(.+):team:([1-9][0-9]*)")
_SHA256 = re.compile(r"[a-f0-9]{64}")
_SIDE = {"home": "away", "away": "home"}
REASONS = {
    "not_500": "没有可核实的 500 网期次记录",
    "notice_missing": "没有同一期可核实的体彩排期通知",
    "notice_fixture_missing": "体彩通知没有唯一的该场场次或该队名称",
    "position_conflict": "500 网与体彩通知的场序或主客位置冲突",
    "fixture_missing": "归档没有指向可复核的接口比赛",
    "fixture_league_mismatch": "500 网与接口比赛赛事不同或属于国家队路线",
    "kickoff_mismatch": "500 网与接口比赛开球不同，或 500 网时间尚未核实",
    "not_empty_placeholder": "接口比赛对应的球队不是无别名的临时编号",
    "opponent_unbound": "对手没有本赛事唯一、有效的正式接口绑定",
    "opponent_unverified": "体彩通知、500 网和接口比赛的对手或主客位置不一致",
    "multiple_fixtures": "同赛事、同开球且同一边为已识别对手的接口比赛不只一场",
    "provider_id_bound": "接口编号已在其他球队的既有绑定或获批对照中出现",
    "name_exists": "通知名与已有球队名称或别名重复，须人工核对",
    "conflicting_notice_names": "同一接口编号在不同期的体彩通知里名称不同，须人工核对",
}


def _name(value):
    if isinstance(value, str) and value.strip():
        try:
            return normalize_team(value).casefold()
        except ValueError:
            return None


def _time(value):
    try:
        return _instant(value)
    except (TypeError, ValueError):
        return None


def _id(value):
    return str(value) if _ID.fullmatch(str(value)) else None


def _checked(root, key, files):
    path = root / key
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ValueError(f"归档路径无效：{key}")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != files.get(key):
        raise ValueError(f"归档 SHA256 不一致：{key}")
    return raw


def _rows(root, key, manifest):
    table = Path(key).stem
    columns = manifest["columns"][table]
    for line in BytesIO(_checked(root, key, manifest["files"])):
        yield dict(zip(columns, json.loads(line), strict=True))


@dataclass(frozen=True)
class _Team:
    id: int
    name: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class _Fixture:
    match_id: str
    league: str
    kickoff: str
    home: int
    away: int
    status: str

    def team_id(self, side):
        return self.home if side == "home" else self.away


@dataclass(frozen=True)
class _Issue:
    path: str
    number: str
    data: dict
    links: list

    @property
    def rows(self):
        return self.data["snapshot"]

    @property
    def check(self):
        return self.data.get("official_verification") or {}

    @property
    def is_500(self):
        url = urlsplit(self.data.get("source_url") or "")
        return (
            url.scheme == "https"
            and url.netloc == "trade.500.com"
            and url.path.rstrip("/") == "/sfc"
            and self.check.get("provider") == "500.com"
            and self.check.get("issue_no") == self.number
            and _SHA256.fullmatch(self.data.get("raw_sha256") or "") is not None
            and self.check.get("provider_raw_sha256") == self.data["raw_sha256"]
        )

    def notice(self, *, retained=False):
        notice = self.check.get("official")
        if not notice and retained:
            notice = self.check.get("last_known_official")
        notice = notice or {}
        checked = _time(self.check.get("checked_at"))
        observed = _time(notice.get("observed_utc"))
        published = _time(notice.get("published_at"))
        if (
            notice.get("issue_no") == self.number
            and notice.get("game", "sfc") == "sfc"
            and notice.get("kind") == "schedule"
            and not notice.get("reason")
            and notice_url_allowed(notice.get("source_url"))
            and _SHA256.fullmatch(notice.get("raw_sha256") or "")
            and checked is not None
            and observed is not None
            and published is not None
            and published <= observed <= checked
        ):
            return notice
        return {}

    def conflicts(self, seq):
        return any(
            diff.get("status") == "conflict"
            and (diff.get("seq") == seq or diff.get("official_seq") == seq)
            for diff in self.check.get("differences", ())
        )


def _unique_slot(rows, seq):
    found = [row for row in rows if row.get("seq") == seq]
    return found[0] if len(found) == 1 else {}


class _Archive:
    def __init__(self, root, manifest, aliases):
        self.files, self.aliases = manifest["files"], aliases
        self.teams, self.names, self.bound = {}, defaultdict(set), defaultdict(set)
        for row in _rows(root, TEAM_FILE, manifest):
            team = _Team(row["id"], row["name"], tuple(json.loads(row["aliases"])))
            self.teams[team.id] = team
            for label in (team.name, *team.aliases):
                if key := _name(label):
                    self.names[key].add(team.id)
                if marker := _BINDING.fullmatch(label):
                    self.bound[marker[2]].add(team.id)
                if marker := _TEMPORARY.fullmatch(label):
                    self.bound[marker[1]].add(team.id)
        self.fixtures, self.kickoffs = {}, defaultdict(list)
        for row in _rows(root, MATCH_FILE, manifest):
            if row["source"] != "apif":
                continue
            fixture = _Fixture(
                row["match_id"],
                row["league"],
                row["kickoff_utc"],
                row["home_team_id"],
                row["away_team_id"],
                row["status"],
            )
            self.fixtures[fixture.match_id] = fixture
            self.kickoffs[fixture.league, _instant(fixture.kickoff)].append(fixture)
        self.issues = []
        for key in sorted(self.files):
            if issue := SFC_FILE.fullmatch(key):
                payload = json.loads(_checked(root, key, self.files))
                if payload["schema_version"] != 1 or payload["issue"]["issue_no"] != issue[1]:
                    raise ValueError(f"胜负彩归档期号或版本不一致：{key}")
                self.issues.append(_Issue(key, issue[1], payload["issue"], payload["matches"]))

    def matches_name(self, team, name):
        return self.names.get(_name(name)) == {team.id}

    def provider_name(self, row, side, team):
        label = row.get(side)
        return self.matches_name(team, label) or self.matches_name(
            team,
            club_name(
                row["league"], row.get(f"provider_{side}_id"), label, across_competitions=True
            ),
        )

    def opponent_id(self, opponent, league, kickoff):
        if re.match(r"(?:apif|fd|fdorg|jc|c500):", opponent.name):
            return None
        prefix = f"apif:{league}:team:"
        ids = {a.removeprefix(prefix) for a in opponent.aliases if a.startswith(prefix)}
        if len(ids) == 1:
            provider = next(iter(ids))
            aliases = self.aliases.get(league, {})
            entry = aliases.get(provider)
            if (
                _id(provider)
                and self.names.get(_name(prefix + provider)) == {opponent.id}
                and (
                    entry is None
                    or entry.get("status") in {"approved", "auto_verified"}
                    and self.matches_name(opponent, entry.get("canonical"))
                    and binding_scope_allows(entry, league, kickoff_utc=kickoff.isoformat())
                )
            ):
                return provider
        return None

    def id_bound_elsewhere(self, provider, provisional):
        if self.bound.get(provider, set()) - {provisional.id}:
            return True
        return any(
            (entry := records.get(provider) or {}).get("status") in {"approved", "auto_verified"}
            and not self.matches_name(provisional, entry.get("canonical"))
            for records in self.aliases.values()
        )

    def opponent_notice_witness(self, current, row, side, official_name, team):
        """Use the same approved 500 identity on an independently linked official slot."""
        provider = row.get(f"provider_{side}_id")
        label = row.get(side)
        approved = club_name(row["league"], provider, label, across_competitions=True)
        if not self.matches_name(team, approved):
            return None
        cutoff = _instant(current.check["checked_at"])
        for issue in self.issues:
            checked = _time(issue.check.get("checked_at"))
            if (
                issue.number >= current.number
                or not issue.is_500
                or checked is None
                or checked > cutoff
            ):
                continue
            notice = issue.notice(retained=True)
            for prior in issue.rows:
                if (
                    witness := self._opponent_witness(
                        issue, notice, prior, team, provider, label, official_name
                    )
                ) is not None:
                    return witness
        return None

    def _opponent_witness(self, issue, notice, row, team, provider, label, official_name):
        seq, match_id = row["seq"], row.get("match_id")
        official = _unique_slot(notice.get("fixtures", ()), seq)
        fixture = self.fixtures.get(match_id)
        if (
            not official
            or issue.conflicts(seq)
            or not fixture
            or fixture.status == "cancelled"
            or row.get("mapping") != "matched"
            or _unique_slot(issue.links, seq).get("match_id") != match_id
            or league_key(row["league"]) != fixture.league
            or _time(row.get("source_kickoff_utc")) != _instant(fixture.kickoff)
        ):
            return None
        names = (row.get("mapping_evidence") or {}).get("names", {})
        for role, opposite in _SIDE.items():
            other = self.teams[fixture.team_id(opposite)]
            if (
                fixture.team_id(role) == team.id
                and row.get(f"provider_{role}_id") == provider
                and row.get(role) == label
                and official.get(role) == official_name
                and names.get(role)
                == {"provider_id": provider, "label": label, "canonical": team.name}
                and self.provider_name(row, opposite, other)
                and self.matches_name(other, official.get(opposite))
            ):
                return dict(
                    issue_no=issue.number,
                    seq=seq,
                    side=role,
                    official_name=official_name,
                    match_id=match_id,
                    sfc_state=issue.path,
                )
        return None


def _pending(issue):
    for row in issue.rows:
        evidence = row.get("mapping_evidence") or {}
        for pending in evidence.get("pending_short_names", ()):
            yield row, pending, evidence.get("possible_fixture") or {}


def _reason(record, code, **context):
    return dict(record, reason_code=code, reason=REASONS[code], **context)


def _skip(record, code, **context):
    return None, _reason(record, code, **context)


def _evaluate(archive, issue, row, pending, possible, data_commit, claims):
    seq, side, given = row["seq"], pending.get("side"), possible.get("match_id")
    listed_id = _id(pending.get("provider_team_id"))
    record = dict(
        issue_no=issue.number,
        seq=seq,
        side=side,
        listed_name=pending.get("listed_name"),
        provider_listed_team_id=listed_id,
        match_id=given,
    )
    listed_key = _name(record["listed_name"])
    if (
        not issue.is_500
        or side not in _SIDE
        or listed_id is None
        or not listed_key
        or listed_id != _id(row.get(f"provider_{side}_id"))
        or row.get(side) != record["listed_name"]
    ):
        return _skip(record, "not_500")
    notice = issue.notice()
    if not notice:
        return _skip(record, "notice_missing")
    official = _unique_slot(notice.get("fixtures", ()), seq)
    canonical = official.get(side)
    if not _name(canonical):
        return _skip(record, "notice_fixture_missing")
    official_positions = {
        (item["seq"], role)
        for item in notice["fixtures"]
        for role in _SIDE
        if _name(item.get(role)) == listed_key
    }
    if (
        issue.conflicts(seq)
        or not _unique_slot(issue.rows, seq)
        or official_positions - {(seq, side)}
    ):
        return _skip(record, "position_conflict")
    fixture = archive.fixtures.get(given)
    if not (_APIF_MATCH.fullmatch(given or "") and fixture and fixture.status != "cancelled"):
        return _skip(record, "fixture_missing")
    league = league_key(row["league"])
    if league != fixture.league or national_league(league):
        return _skip(record, "fixture_league_mismatch")
    kickoff = _time(row.get("source_kickoff_utc"))
    if row.get("kickoff_basis") != "provider" or not (
        kickoff is not None
        and kickoff == _time(row.get("kickoff_utc")) == _instant(fixture.kickoff)
    ):
        return _skip(record, "kickoff_mismatch")
    provisional = archive.teams[fixture.team_id(side)]
    marker = _TEMPORARY.fullmatch(provisional.name)
    if not marker or possible.get(side) != provisional.name:
        return _skip(record, "not_empty_placeholder")
    provider_id = marker[1]
    record["provider_team_id"] = provider_id
    opposite = _SIDE[side]
    opponent = archive.teams[fixture.team_id(opposite)]
    if possible.get(opposite) != opponent.name or not archive.provider_name(
        row, opposite, opponent
    ):
        return _skip(record, "opponent_unverified")
    opponent_official = official.get(opposite)
    witness = None
    if not archive.matches_name(opponent, opponent_official):
        witness = archive.opponent_notice_witness(issue, row, opposite, opponent_official, opponent)
        if witness is None:
            return _skip(record, "opponent_unverified")
    candidates = [
        game.match_id
        for game in archive.kickoffs[league, kickoff]
        if game.team_id(opposite) == opponent.id
    ]
    if candidates != [given]:
        return _skip(record, "multiple_fixtures", candidate_ids=sorted(candidates))
    claims[provider_id].append(
        dict(issue_no=issue.number, seq=seq, side=side, notice_name=canonical)
    )
    opponent_id = archive.opponent_id(opponent, league, kickoff)
    if opponent_id is None:
        return _skip(record, "opponent_unbound")
    if provisional.aliases or row.get("match_id") is not None:
        return _skip(record, "not_empty_placeholder")
    if archive.id_bound_elsewhere(provider_id, provisional):
        return _skip(record, "provider_id_bound")
    if archive.names.get(_name(canonical)):
        return _skip(record, "name_exists", notice_name=canonical)
    observed = _time(issue.data.get("observed_utc"))
    checked = _time(issue.check.get("checked_at"))
    if observed is None or checked is None or observed > checked:
        return _skip(record, "not_500")
    files = [issue.path, TEAM_FILE, MATCH_FILE]
    if witness is not None:
        files.append(witness["sfc_state"])
    evidence = dict(
        record,
        league=league,
        notice_name=canonical,
        kickoff_utc=kickoff.isoformat(),
        observed_utc=observed.isoformat(),
        home_team_id=fixture.home,
        away_team_id=fixture.away,
        opponent=opponent.name,
        opponent_provider_team_id=opponent_id,
        opponent_notice_witness=witness,
        notice_url=notice["source_url"],
        notice_sha256=notice["raw_sha256"],
        data_commit=data_commit,
        files={key: archive.files[key] for key in files},
    )
    return dict(
        provider_team_id=provider_id,
        league=league,
        canonical=canonical,
        evidence=evidence,
        evidence_sha256=evidence_digest(evidence),
    ), None


def propose(archive, *, data_commit, aliases):
    """Read only one offline feed snapshot and return proposals and explicit refusals."""
    if not re.fullmatch(r"[a-f0-9]{40}", data_commit):
        raise ValueError("请提供固定数据提交的完整 SHA")
    validate_approvals(aliases)
    root = Path(archive).resolve(strict=True)
    manifest_path = root / "feed_manifest.json"
    if manifest_path.is_symlink():
        raise ValueError("归档清单须是固定文件")
    manifest_raw = manifest_path.read_bytes()
    if (root / ".git").exists():
        committed = subprocess.check_output(
            ["git", "-C", root, "show", f"{data_commit}:feed_manifest.json"]
        )
        if committed != manifest_raw:
            raise ValueError("归档清单与指定数据提交不符")
    manifest = json.loads(manifest_raw)
    data = _Archive(root, manifest, aliases)
    candidates, refusals, claims = [], [], defaultdict(list)
    for issue in data.issues:
        for row, pending, possible in _pending(issue):
            proposal, refusal = _evaluate(data, issue, row, pending, possible, data_commit, claims)
            if proposal is not None:
                candidates.append(proposal)
            else:
                refusals.append(refusal)
    conflicts = {
        provider: entries
        for provider, entries in claims.items()
        if len({entry["notice_name"] for entry in entries}) > 1
    }
    for refusal in refusals:
        if entries := conflicts.get(refusal.get("provider_team_id")):
            refusal["notice_names"] = entries
    proposals = {}
    for candidate in candidates:
        provider = candidate["provider_team_id"]
        if provider in conflicts:
            evidence = candidate["evidence"]
            record = {
                key: evidence[key] for key in ("issue_no", "seq", "side", "listed_name", "match_id")
            }
            refusals.append(
                _reason(
                    record,
                    "conflicting_notice_names",
                    provider_team_id=provider,
                    notice_names=conflicts[provider],
                )
            )
        else:
            proposals[provider] = (
                candidate  # Keep the latest matching issue for a single review per provider ID.
            )
    return {
        "data_commit": data_commit,
        "proposals": sorted(
            proposals.values(),
            key=lambda row: (
                row["evidence"]["issue_no"],
                row["evidence"]["seq"],
                row["evidence"]["side"],
            ),
        ),
        "refusals": sorted(
            refusals, key=lambda row: (row["issue_no"], row["seq"], row["side"] or "")
        ),
    }


def _position(record):
    side = {"home": "主队", "away": "客队"}.get(record["side"], "主客未知")
    return f"{record['issue_no']} 期第 {record['seq']} 场{side}"


def render_proposals(result):
    lines = [
        "# 胜负彩体彩通知定名提案",
        "",
        f"固定数据提交 `{result['data_commit']}`。",
        f"待所有者逐队核对 {len(result['proposals'])} 条，未出提案 {len(result['refusals'])} 条。",
        "",
    ]
    for candidate in result["proposals"]:
        evidence = candidate["evidence"]
        beijing = _instant(evidence["kickoff_utc"]).astimezone(BEIJING)
        lines.extend(
            (
                f"- {_position(evidence)}，体彩名「{candidate['canonical']}」，"
                f"500 网「{evidence['listed_name']}」"
                f"（{evidence['provider_listed_team_id']}）。{candidate['league']}，"
                f"北京时间 {beijing:%Y-%m-%d %H:%M}，接口球队 `{candidate['provider_team_id']}`，"
                f"比赛 `{evidence['match_id']}`，对手 {evidence['opponent']}"
                f"（{evidence['opponent_provider_team_id']}）。"
                f" [体彩通知]({evidence['notice_url']})",
                f"  证据 SHA256 `{candidate['evidence_sha256']}`。",
            )
        )
    if result["refusals"]:
        lines.extend(("", "## 未出提案", ""))
    for record in result["refusals"]:
        lines.append(f"- {_position(record)}「{record['listed_name']}」 {record['reason']}。")
        for entry in record.get("notice_names", ()):
            lines.append(f"  - {_position(entry)}，通知名「{entry['notice_name']}」。")
    return "\n".join(lines) + "\n"


def main(argv=None):
    from zucai.sources.apif_command import ALIASES

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--data-commit", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--aliases", type=Path, default=ALIASES)
    args = parser.parse_args(argv)
    result = propose(
        args.archive, data_commit=args.data_commit, aliases=json.loads(args.aliases.read_bytes())
    )
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "proposals.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (args.out / "README.md").write_text(render_proposals(result), encoding="utf-8")


if __name__ == "__main__":
    main()
