"""Optional round and shootout snapshots. Legacy feeds omit both descriptors."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime

from zucai.models import MatchRound, MatchShootout
from zucai.sources.api_common import penalty_score

ROUND_FILE = "state/match_rounds.jsonl"
SHOOTOUT_FILE = "state/match_shootouts.jsonl"
VIA = {"own_row", "import_target", "counterpart", "points_here", "result_link"}


@dataclass(frozen=True)
class _Snapshot:
    model: type
    file: str
    name: str

    @property
    def table(self):
        return self.model.__tablename__

    @property
    def columns(self):
        return list(self.model.__table__.columns.keys())


ROUNDS = _Snapshot(MatchRound, ROUND_FILE, "轮次")
SHOOTOUTS = _Snapshot(MatchShootout, SHOOTOUT_FILE, "点球")


def _validate(row, spec):
    if not isinstance(row, (tuple, list)) or len(row) != 8:
        raise ValueError(f"{spec.name}存档列数无效")
    match, provider, key, first, second, via, at, sha = row
    if spec is SHOOTOUTS:
        if penalty_score({"home": first, "away": second}) is None:
            raise ValueError("点球存档比分无效")
    elif (
        (first is None and second is None)
        or (first is not None and (not isinstance(first, str) or not first.strip()))
        or (
            second is not None
            and (provider != "fdorg" or type(second) is not int or not 0 < second < 2**63)
        )
    ):
        raise ValueError(f"{spec.name}存档字段无效")
    if (
        not isinstance(match, str)
        or not match
        or provider not in ("apif", "fdorg")
        or not isinstance(key, str)
        or not re.fullmatch(provider + r":[1-9][0-9]*", key)
        or not isinstance(via, str)
        or via not in VIA
        or (via == "own_row") != (match == key)
        or not isinstance(at, str)
        or datetime.fromisoformat(at).tzinfo is None
        or (sha is not None and (not isinstance(sha, str) or not re.fullmatch("[a-f0-9]{64}", sha)))
    ):
        raise ValueError(f"{spec.name}存档字段无效")


def export_rounds(db, archive, spec=ROUNDS):
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (spec.table,)
    ).fetchone():
        return None
    if not db.execute(f"SELECT 1 FROM {spec.table} LIMIT 1").fetchone():
        return None
    path = archive / spec.file
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    columns = spec.columns
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for record in db.execute(
            f"SELECT {','.join(columns)} FROM {spec.table} ORDER BY match_id,provider"
        ):
            row = list(record)
            _validate(row, spec)
            stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
            count += 1
    return dict(version=1, columns=spec.columns, count=count)


def validate_round_manifest(meta, spec=ROUNDS):
    if spec.table not in meta and spec.file not in meta["files"]:
        return False
    block = meta.get(spec.table)
    sha = meta["files"].get(spec.file)
    if (
        not isinstance(block, dict)
        or set(block) != {"version", "columns", "count"}
        or type(block["version"]) is not int
        or block["version"] != 1
        or block["columns"] != spec.columns
        or type(block["count"]) is not int
        or block["count"] < 1
        or not isinstance(sha, str)
        or not re.fullmatch("[0-9a-f]{64}", sha)
    ):
        raise ValueError(f"{spec.name}清单、哈希或行数无效")
    return True


def restore_rounds(db, archive, meta, spec=ROUNDS):
    if not validate_round_manifest(meta, spec):
        return
    path = archive / spec.file
    if path.is_symlink() or not path.resolve().is_relative_to(archive.resolve()):
        raise ValueError(f"{spec.name}文件路径不安全")
    digest = hashlib.sha256()
    count = 0
    previous = None
    with path.open("rb") as stream:

        def records():
            nonlocal previous, count
            for line in stream:
                digest.update(line)
                row = json.loads(line)
                _validate(row, spec)
                if previous is not None and row[:2] <= previous:
                    raise ValueError(f"{spec.name}主键重复或次序错误")
                previous = row[:2]
                count += 1
                yield row

        db.executemany(
            f"INSERT INTO {spec.table} ({','.join(spec.columns)}) VALUES (?,?,?,?,?,?,?,?)",
            records(),
        )
    if count != meta[spec.table]["count"] or digest.hexdigest() != meta["files"][spec.file]:
        raise ValueError(f"{spec.name}存档行数或哈希不符")
    if db.execute(f"PRAGMA foreign_key_check({spec.table})").fetchone():
        raise ValueError(f"{spec.name}对应的比赛不存在")
