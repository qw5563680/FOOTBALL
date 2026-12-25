"""Append-only kickoff changes and the limited use of their previous times."""

import hashlib
import json
import re
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import func, select

from zucai.models import ApifFixtureIndex, MatchKickoffMove
from zucai.sources.apif_stats import instant

TABLE = MatchKickoffMove.__tablename__
MOVE_FILE = f"state/{TABLE}.jsonl"
COLUMNS = tuple(MatchKickoffMove.__table__.columns.keys())
WINDOW = timedelta(hours=3)
REFUSAL = "已完场的比赛开球改动超过三小时，不自动改"
_STATUSES = ("scheduled", "finished", "cancelled")


def _utc(value):
    return instant(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def move_kickoff(
    session, match, kickoff, status, *, writer, captured_utc, raw_sha256="", raw_location=""
):
    """Validate the observation even for inserts. Caller owns the transaction and status."""
    if not isinstance(writer, str) or not writer.strip() or not captured_utc:
        raise ValueError("写入开球须提供 writer 和 captured_utc")
    captured = _utc(captured_utc)
    new = _utc(kickoff)
    if match is None or instant(match.kickoff_utc) == instant(new):
        return
    old = _utc(match.kickoff_utc)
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
        raw_location=raw_location or "",
        applied=int(not refused),
        reason=REFUSAL if refused else "",
        moved_index_fixtures=[],
        released_claims=[],
    )
    session.add(move)
    if refused:
        return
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
            or row["released_claims"] != []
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
            old == new
            or row["applied"] != int(not refused)
            or row["reason"] != (REFUSAL if refused else "")
            or (refused and moved)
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
