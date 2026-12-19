"""Optional match_rounds snapshot. Older feeds have neither file nor descriptor."""

import hashlib
import json
import re
from datetime import datetime

from zucai.models import MatchRound

ROUND_FILE = "state/match_rounds.jsonl"
COLUMNS = list(MatchRound.__table__.columns.keys())
VIA = {"own_row", "import_target", "counterpart", "points_here", "result_link"}


def _validate(row):
    if not isinstance(row, (tuple, list)) or len(row) != len(COLUMNS):
        raise ValueError("轮次存档列数无效")
    match, provider, key, label, day, via, at, sha = row
    if (
        not isinstance(match, str)
        or not match
        or provider not in ("apif", "fdorg")
        or not isinstance(key, str)
        or not re.fullmatch(provider + r":[1-9][0-9]*", key)
        or (label is None and day is None)
        or (label is not None and (not isinstance(label, str) or not label.strip()))
        or (
            day is not None and (provider != "fdorg" or type(day) is not int or not 0 < day < 2**63)
        )
        or not isinstance(via, str)
        or via not in VIA
        or (via == "own_row") != (match == key)
        or not isinstance(at, str)
        or datetime.fromisoformat(at).tzinfo is None
        or (sha is not None and (not isinstance(sha, str) or not re.fullmatch("[a-f0-9]{64}", sha)))
    ):
        raise ValueError("轮次存档字段无效")


def export_rounds(db, archive):
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='match_rounds'"
    ).fetchone():
        return None
    if not db.execute("SELECT 1 FROM match_rounds LIMIT 1").fetchone():
        return None
    path = archive / ROUND_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for record in db.execute(
            f"SELECT {','.join(COLUMNS)} FROM match_rounds ORDER BY match_id,provider"
        ):
            row = list(record)
            _validate(row)
            stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
            count += 1
    return dict(version=1, columns=COLUMNS, count=count)


def validate_round_manifest(meta):
    if "match_rounds" not in meta and ROUND_FILE not in meta["files"]:
        return False
    block = meta.get("match_rounds")
    sha = meta["files"].get(ROUND_FILE)
    if (
        not isinstance(block, dict)
        or set(block) != {"version", "columns", "count"}
        or type(block["version"]) is not int
        or block["version"] != 1
        or block["columns"] != COLUMNS
        or type(block["count"]) is not int
        or block["count"] < 1
        or not isinstance(sha, str)
        or not re.fullmatch("[0-9a-f]{64}", sha)
    ):
        raise ValueError("轮次清单、哈希或行数无效")
    return True


def restore_rounds(db, archive, meta):
    if not validate_round_manifest(meta):
        return
    path = archive / ROUND_FILE
    if path.is_symlink() or not path.resolve().is_relative_to(archive.resolve()):
        raise ValueError("轮次文件路径不安全")
    digest = hashlib.sha256()
    count = 0
    previous = None
    with path.open("rb") as stream:

        def records():
            nonlocal previous, count
            for line in stream:
                digest.update(line)
                row = json.loads(line)
                _validate(row)
                if previous is not None and row[:2] <= previous:
                    raise ValueError("轮次主键重复或次序错误")
                previous = row[:2]
                count += 1
                yield row

        db.executemany(
            f"INSERT INTO match_rounds ({','.join(COLUMNS)}) VALUES (?,?,?,?,?,?,?,?)", records()
        )
    if count != meta["match_rounds"]["count"] or digest.hexdigest() != meta["files"][ROUND_FILE]:
        raise ValueError("轮次存档行数或哈希不符")
    if db.execute("PRAGMA foreign_key_check(match_rounds)").fetchone():
        raise ValueError("轮次对应的比赛不存在")
