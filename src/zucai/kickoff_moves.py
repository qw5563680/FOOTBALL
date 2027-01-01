"""Append-only kickoff changes and the limited use of their previous times."""

import hashlib
import json
import os
import re
from collections import defaultdict
from dataclasses import replace
from datetime import timedelta

from sqlalchemy import func, select

from zucai.models import ApifFixtureIndex, Match, MatchKickoffMove, Result
from zucai.sources.apif_stats import instant

TABLE = MatchKickoffMove.__tablename__
MOVE_FILE = f"state/{TABLE}.jsonl"
COLUMNS = tuple(MatchKickoffMove.__table__.columns.keys())
WINDOW = timedelta(hours=3)
REFUSAL = "已完场的比赛开球改动超过三小时，不自动改"
CLAIM_REFUSAL = "认领没有跟到新时间，也不是同场已取消的竞彩"
FD_REFUSAL = "不留用联赛的新时间已有 fd 或 fdorg 同场"
TEAM_CHANGED = "接口改了这一场的球队或主客，等清单核对"
_STATUSES = ("scheduled", "finished", "cancelled")


def _utc(value):
    return instant(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def move_kickoff(
    session,
    match,
    kickoff,
    status,
    *,
    writer,
    captured_utc,
    raw_sha256="",
    raw_location="",
    status_only=False,
    released_claims=(),
    refusal="",
):
    """Validate the observation even for inserts. Caller owns the transaction and status."""
    if not isinstance(writer, str) or not writer.strip() or not captured_utc:
        raise ValueError("写入开球须提供 writer 和 captured_utc")
    captured = _utc(captured_utc)
    new = _utc(kickoff)
    if match is None:
        return
    old = _utc(match.kickoff_utc)
    if old == new and not (status_only and status != match.status):
        return
    if refusal:
        if refusal not in (CLAIM_REFUSAL, FD_REFUSAL):
            raise ValueError("改期记录原因无效")
        prior = session.scalar(
            select(MatchKickoffMove)
            .where(
                MatchKickoffMove.match_id == match.match_id,
                MatchKickoffMove.applied == 0,
                MatchKickoffMove.raw_sha256 == (raw_sha256 or ""),
                MatchKickoffMove.new_kickoff_utc == new,
            )
            .limit(1)
        )
        if prior is not None:
            return prior
    refused = match.status == "finished" and abs(instant(new) - instant(old)) > WINDOW
    if (
        refused
        and session.scalar(
            select(MatchKickoffMove.seq)
            .where(
                MatchKickoffMove.match_id == match.match_id,
                MatchKickoffMove.applied == 0,
                MatchKickoffMove.reason == REFUSAL,
                MatchKickoffMove.old_kickoff_utc == old,
                MatchKickoffMove.new_kickoff_utc == new,
            )
            .limit(1)
        )
        is not None
    ):
        # Repeated or alternating proposals do not consume a new sequence number.
        return
    seq = session.scalar(
        select(func.max(MatchKickoffMove.seq)).where(MatchKickoffMove.match_id == match.match_id)
    )
    move = MatchKickoffMove(
        match_id=match.match_id,
        seq=(seq or 0) + 1,
        old_kickoff_utc=old,
        new_kickoff_utc=new,
        old_status=match.status,
        new_status=status or match.status,
        writer=writer,
        captured_utc=captured,
        raw_sha256=raw_sha256 or "",
        raw_location=_archived_location(raw_location or ""),
        applied=int(not (refused or refusal)),
        reason=REFUSAL if refused else refusal,
        moved_index_fixtures=[],
        released_claims=sorted(released_claims),
    )
    session.add(move)
    if not move.applied or old == new:
        return move
    session.info.pop("t181_linked_scores", None)
    match.kickoff_utc = new
    moved = []
    for index in session.scalars(
        select(ApifFixtureIndex).where(ApifFixtureIndex.match_id == match.match_id)
    ):
        if abs(instant(index.kickoff_utc) - instant(new)) <= WINDOW:
            continue
        change = dict(
            previous_kickoff_utc=_utc(index.kickoff_utc),
            captured_utc=captured,
            raw_sha256=move.raw_sha256,
            basis="follow_match",
            match_id=match.match_id,
            seq=move.seq,
        )
        index.evidence = {
            **index.evidence,
            "kickoff_history": [*index.evidence.get("kickoff_history", []), change],
        }
        index.kickoff_utc = new
        moved.append(index.provider_fixture_id)
    move.moved_index_fixtures = moved
    return move


def _archived_location(location):
    """Keep a stable member name, never a runner's temporary directory."""
    path = str(location).replace("\\", "/")
    # The lottery backup and the 14-match list have a web address instead of a stored page.
    if path.startswith(("release:", "http://", "https://")):
        return path
    if "state/catalogue/" in path:
        return "state/catalogue/" + path.split("state/catalogue/", 1)[1]
    member = re.search(r"(?:^|/)((?:api-football|football-data-org)/.+)$", path)
    if not member:
        return path.rsplit("/", 1)[-1]
    run = os.environ.get("GITHUB_RUN_ID")
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT")
    if run and attempt:
        if os.environ.get("GITHUB_JOB") == "collect" and member[1].startswith("api-football/"):
            return f"state/catalogue/{run}-{attempt}/backfill/{member[1]}"
        return f"stats-raw-{run}-{attempt}.zip#{member[1]}"
    return member[1]


def validate_schedule_identity(match, game, sides, source):
    """Check the stored owner without changing either team's identity."""
    if (
        match.source != source
        or match.league != game.league
        or match.result_provider not in (None, source)
    ):
        raise ValueError("既有比赛的来源、联赛或主客身份冲突，须人工复核")
    pair = match.home_team_id, match.away_team_id
    if pair != tuple(side.team.id if side.team else None for side in sides):
        raise ValueError(TEAM_CHANGED)
    return pair


def schedule_observation(
    session,
    match,
    game,
    sides,
    *,
    source,
    seen,
    raw_sha256,
    raw_location,
    retain,
    replay,
    link_only=False,
):
    """Prepare the own row inside the importer's savepoint, before checking new targets.

    Every later identity/link check can still roll the move and releases back together.
    Only the two explicit refusals commit a record without accepting the observation.
    """
    if not match:
        return game, None
    old = instant(match.kickoff_utc)
    cancelled = game.status in {"PST", "CANC", "ABD", "POSTPONED", "CANCELLED"}
    if cancelled:
        if match.status == "finished" and game.kickoff_utc != old:
            raise ValueError("已有比分的比赛不能按其他时间的延期通知取消")
        game = replace(game, kickoff_utc=old)
    # A replay or stale page must still pass the original counterpart and score gates.
    if match.result_checked_utc and seen <= instant(match.result_checked_utc):
        return game, None
    # Without a resolved team we cannot move anything. Preserve T175's duplicate
    # classification before _persist checks the own row for a changed team.
    if (
        source == "apif"
        and not retain
        and any(side.team is None and side.binding is None for side in sides)
    ):
        return game, None
    pair = validate_schedule_identity(match, game, sides, source)
    new = game.kickoff_utc
    large = abs(new - old) > WINDOW
    if large and (
        (match.counterpart_id or "").startswith("fd:")
        or (match.status == "finished" and not cancelled)
    ):
        # Leave an existing FD link to the importer's original conflict checks. A finished match
        # keeps its clock there, and move_kickoff records the refusal for the owner (T210-3).
        return game, None
    if not large and not link_only and (not cancelled or match.status == "finished"):
        return game, None
    unsettled = match.status in ("scheduled", "cancelled") and not session.get(
        Result, match.match_id
    )
    finished = game.status in {"FT", "AET", "PEN", "FINISHED"}
    eligible = finished or (game.status in {"NS", "TIMED"} and seen < new)
    releases = []
    refusal = ""
    if link_only:
        if large or old == new or not (unsettled and eligible and match.status == "scheduled"):
            return game, None
        last = session.scalar(
            select(func.max(MatchKickoffMove.captured_utc)).where(
                MatchKickoffMove.match_id == match.match_id
            )
        )
        if last and seen <= instant(last):
            return game, None
        status = match.status
    elif cancelled:
        if not unsettled:
            raise ValueError("已有比分的比赛不能由延期通知取消")
        if match.status == "cancelled":
            return game, None
        status = "cancelled"
    else:
        if not (unsettled and eligible and not match.counterpart_id):
            raise ValueError("原比赛、采到时刻或接口状态不符合跨三小时改期条件")
        status = "finished" if finished else "scheduled"
        for claim in session.scalars(select(Match).where(Match.counterpart_id == match.match_id)):
            if (
                claim.source != "jc"
                or claim.league != match.league
                or (claim.home_team_id, claim.away_team_id) != pair
            ):
                refusal = CLAIM_REFUSAL
            elif abs(instant(claim.kickoff_utc) - new) > WINDOW:
                if claim.status != "cancelled":
                    refusal = CLAIM_REFUSAL
                else:
                    releases.append(claim)
        if (
            source == "apif"
            and not retain
            and session.scalar(
                select(Match.match_id)
                .where(
                    Match.source.in_(("fd", "fdorg")),
                    Match.league == match.league,
                    Match.home_team_id == pair[0],
                    Match.away_team_id == pair[1],
                    Match.kickoff_utc.between(new - WINDOW, new + WINDOW),
                )
                .limit(1)
            )
        ):
            refusal = FD_REFUSAL
    move = move_kickoff(
        session,
        match,
        new,
        status,
        writer="reschedule_replay" if replay and not link_only else f"{source}_schedule",
        captured_utc=seen,
        raw_sha256=raw_sha256,
        raw_location=raw_location,
        status_only=cancelled,
        refusal=refusal,
        released_claims=[] if refusal else [claim.match_id for claim in releases],
    )
    if refusal:
        return game, move
    for claim in releases:
        claim.counterpart_id = None
    session.flush()
    return game, move


def has_moves_table(db):
    return (
        db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone()
        is not None
    )


def previous_kickoffs(db):
    """Read old/frozen databases without creating any tables."""
    if not has_moves_table(db):
        return {}
    return _group(
        db.execute("SELECT match_id,old_kickoff_utc FROM match_kickoff_moves WHERE applied=1")
    )


def _group(pairs):
    result = defaultdict(set)
    for key, stamp in pairs:
        result[key].add(instant(stamp))
    return dict(result)


def session_kickoffs(session):
    return previous_kickoffs(session.connection().connection.driver_connection)


def proof_kickoff(current, recorded, previous):
    """A proof needs the exact old instant and no more than three hours' net drift."""
    if current == recorded:
        return True
    if not previous:
        return False
    now, old = instant(current), instant(recorded)
    return abs(now - old) <= WINDOW and old in previous


def within_link_window(provider, counterpart):
    """Both live clocks must still describe the same match after individual corrections."""
    return abs(instant(provider) - instant(counterpart)) <= WINDOW


def _validate(rows, matches):
    last = {}
    sequence = {}
    keys = set()
    for row in rows:
        key = row["match_id"]
        seq = row["seq"]
        moved = row["moved_index_fixtures"]
        released = row["released_claims"]
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"[^:\s]+:\S+", key)
            or type(seq) is not int
            or seq < 1
            or any(row[field] not in _STATUSES for field in ("old_status", "new_status"))
            or not isinstance(row["writer"], str)
            or not row["writer"].strip()
            or not isinstance(row["raw_sha256"], str)
            or (row["raw_sha256"] and not re.fullmatch("[0-9a-f]{64}", row["raw_sha256"]))
            or not isinstance(row["raw_location"], str)
            or type(row["applied"]) is not int
            or row["applied"] not in (0, 1)
            or not isinstance(row["reason"], str)
            or not isinstance(moved, list)
            or any(not isinstance(x, str) or not re.fullmatch("[1-9][0-9]*", x) for x in moved)
            or len(set(moved)) != len(moved)
            or not isinstance(released, list)
            or any(not isinstance(x, str) or not re.fullmatch(r"jc:[^:\s]+", x) for x in released)
            or len(set(released)) != len(released)
            or (released and not row["applied"])
        ):
            raise ValueError("改期记录字段无效")
        if (key, seq) in keys:
            raise ValueError("改期记录主键重复")
        keys.add((key, seq))
        for field in ("old_kickoff_utc", "new_kickoff_utc", "captured_utc"):
            if not isinstance(row[field], str) or row[field] != _utc(row[field]):
                raise ValueError("改期记录时间无效")
        old, new = row["old_kickoff_utc"], row["new_kickoff_utc"]
        refused = row["old_status"] == "finished" and abs(instant(new) - instant(old)) > WINDOW
        if (
            (old == new and (row["old_status"] == row["new_status"] or not row["applied"] or moved))
            or (row["applied"] and (refused or row["reason"]))
            or (
                not row["applied"]
                and (
                    moved
                    or row["reason"] not in ((REFUSAL,) if refused else (CLAIM_REFUSAL, FD_REFUSAL))
                )
            )
        ):
            raise ValueError("改期记录原因或执行结果无效")
        if key not in matches:
            continue  # Backup IDs can disappear. Keep their standalone history.
        if seq != sequence.get(key, 0) + 1:
            raise ValueError("改期记录序号不连续")
        sequence[key] = seq
        if row["applied"]:
            if old != last.get(key, old):
                raise ValueError("改期记录开球时间不连续")
            last[key] = new
    if any(instant(new) != instant(matches[key]) for key, new in last.items()):
        raise ValueError("改期记录最后一次开球与比赛不符")


def _live(db):
    return dict(
        db.execute(
            "SELECT match_id,kickoff_utc FROM matches WHERE match_id IN "
            "(SELECT match_id FROM match_kickoff_moves)"
        )
    )


def export_moves(db, archive):
    if not has_moves_table(db):
        return None
    rows = []
    for values in db.execute(f"SELECT {','.join(COLUMNS)} FROM {TABLE} ORDER BY match_id,seq"):
        row = dict(zip(COLUMNS, values, strict=True))
        for key in ("moved_index_fixtures", "released_claims"):
            row[key] = json.loads(row[key])
        rows.append(row)
    if not rows:
        return None
    _validate(rows, _live(db))
    # 第一笔改期出档后，旧程序会拒绝未知文件。只能向前修，不能撤掉读取这一半。
    target = archive / MOVE_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(
                json.dumps(list(row.values()), ensure_ascii=False, separators=(",", ":")) + "\n"
            )
    return dict(version=1, columns=list(COLUMNS), count=len(rows))


def validate_moves_manifest(meta):
    if not isinstance(meta, dict) or not isinstance(meta.get("files"), dict):
        raise ValueError("改期记录 manifest 文件清单无效")
    files = meta["files"]
    if TABLE not in meta and MOVE_FILE not in files:
        return False
    block = meta.get(TABLE)
    if (
        not isinstance(block, dict)
        or set(block) != {"version", "columns", "count"}
        or type(block["version"]) is not int
        or block["version"] != 1
        or block["columns"] != list(COLUMNS)
        or type(block["count"]) is not int
        or block["count"] < 1
        or not isinstance(files.get(MOVE_FILE), str)
        or not re.fullmatch("[0-9a-f]{64}", files[MOVE_FILE])
    ):
        raise ValueError("改期记录 manifest 或文件哈希无效")
    return True


def _read(archive, meta):
    if not validate_moves_manifest(meta):
        return []
    target = archive / MOVE_FILE
    if (
        target.is_symlink()
        or not target.resolve().is_relative_to(archive.resolve())
        or not target.is_file()
    ):
        raise ValueError("改期记录文件路径无效")
    raw = target.read_bytes()
    if hashlib.sha256(raw).hexdigest() != meta["files"][MOVE_FILE]:
        raise ValueError("改期记录哈希校验失败")
    values = [json.loads(line) for line in raw.splitlines()]
    if len(values) != meta[TABLE]["count"] or any(
        not isinstance(v, list) or len(v) != len(COLUMNS) for v in values
    ):
        raise ValueError("改期记录行数或列数无效")
    return [dict(zip(COLUMNS, v, strict=True)) for v in values]


def archived_kickoffs(archive, meta, matches):
    rows = _read(archive, meta)
    if not rows:
        return {}
    _validate(rows, {key: game["kickoff_utc"] for key, game in matches.items()})
    return _group((r["match_id"], r["old_kickoff_utc"]) for r in rows if r["applied"])


def restore_moves(db, archive, meta):
    rows = _read(archive, meta)
    if not rows:
        return
    _validate(rows, dict(db.execute("SELECT match_id,kickoff_utc FROM matches")))
    for row in rows:
        for key in ("moved_index_fixtures", "released_claims"):
            row[key] = json.dumps(row[key])
    db.executemany(
        f"INSERT INTO {TABLE} ({','.join(COLUMNS)}) VALUES ({','.join('?' for _ in COLUMNS)})",
        [tuple(row.values()) for row in rows],
    )
