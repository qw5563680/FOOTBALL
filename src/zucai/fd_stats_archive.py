"""Optional FD identity evidence, separate from legacy technical row formats."""

import json
import sqlite3

from zucai.fd_stats_links import FD_LINK_COLUMNS, FD_LINK_FILE, _digest, validate_fd_links

# To roll back, set only WRITE_VERSION to 1. Reverting this PR would lose the
# reader needed for already published v2 archives.
WRITE_VERSION = 2
_EVIDENCE = FD_LINK_COLUMNS.index("evidence")
_ALIAS_HASH = FD_LINK_COLUMNS.index("aliases_sha256")


def validate_fd_links_manifest(meta):
    """A descriptor and its hash-listed file must either both exist or both be absent."""
    block = meta.get("fd_stats_links")
    listed = FD_LINK_FILE in meta["files"]
    if "fd_stats_links" not in meta and not listed:
        return False
    version = block.get("version") if isinstance(block, dict) else None
    fields = {"version", "columns", "count"}
    if version == 2:
        fields.add("alias_tables")
    if (
        not listed
        or not isinstance(block, dict)
        or set(block) != fields
        or type(version) is not int
        or version not in (1, 2)
        or block.get("columns") != list(FD_LINK_COLUMNS)
        or type(block.get("count")) is not int
        or block["count"] < 1
        or (
            version == 2
            and (
                type(block["alias_tables"]) is not int
                or not 0 <= block["alias_tables"] <= block["count"]
            )
        )
    ):
        raise ValueError("fd 统计关联 manifest 字段、文件或行数无效")
    return True


def _join_evidence(evidence, aliases):
    # Match the database JSON serializer, including field order, escapes and spaces.
    return json.dumps({"version": evidence["version"], "aliases": aliases, **evidence})


def _split_evidence(row, tables):
    evidence = json.loads(row[_EVIDENCE])
    aliases = evidence.pop("aliases")
    key = row[_ALIAS_HASH]
    raw = json.dumps(aliases)
    # Even the same canonical hash can have distinct original key orders.
    if tables.get(key, raw) != raw or _join_evidence(evidence, aliases) != row[_EVIDENCE]:
        return row
    tables[key] = raw
    row[_EVIDENCE] = json.dumps(evidence)
    return row


def _read_alias_table(line, tables):
    key = line.get("aliases_sha256")
    raw = line.get("aliases")
    if (
        set(line) != {"aliases_sha256", "aliases"}
        or not isinstance(key, str)
        or not isinstance(raw, str)
        or key in tables
    ):
        raise ValueError("fd 队名表重复或格式无效")
    aliases = json.loads(raw)
    if not isinstance(aliases, dict) or _digest(aliases) != key:
        raise ValueError("fd 队名表内容校验失败")
    tables[key] = aliases


def _expand_evidence(row, tables, used):
    if not isinstance(row[_EVIDENCE], str):
        raise ValueError("fd 统计关联证据类型无效")
    evidence = json.loads(row[_EVIDENCE])
    if not isinstance(evidence, dict) or "version" not in evidence:
        raise ValueError("fd 统计关联证据格式无效")
    if "aliases" not in evidence:
        key = row[_ALIAS_HASH]
        if not isinstance(key, str) or key not in tables:
            raise ValueError("fd 统计关联缺队名表")
        row[_EVIDENCE] = _join_evidence(evidence, tables[key])
        used.add(key)


def export_fd_links(db, archive):
    """Export only nonempty, validated evidence; old feeds remain descriptor-free."""
    count = len(validate_fd_links(db))
    if not count:
        return None
    if type(WRITE_VERSION) is not int or WRITE_VERSION not in (1, 2):
        raise ValueError("fd 统计关联写入版本无效")
    target = archive / FD_LINK_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor = {"version": WRITE_VERSION, "columns": list(FD_LINK_COLUMNS), "count": count}
    rows = db.execute(
        f"SELECT {','.join(FD_LINK_COLUMNS)} FROM fd_stats_links ORDER BY provider_fixture_id"
    )
    tables = {}
    if WRITE_VERSION == 2:
        rows = [_split_evidence(list(row), tables) for row in rows]
        descriptor["alias_tables"] = len(tables)
    with target.open("w", encoding="utf-8", newline="\n") as stream:
        for key, raw in sorted(tables.items()):
            header = {"aliases_sha256": key, "aliases": raw}
            stream.write(json.dumps(header, ensure_ascii=False, separators=(",", ":")) + "\n")
        for row in rows:
            stream.write(json.dumps(list(row), ensure_ascii=False, separators=(",", ":")) + "\n")
    return descriptor


def restore_fd_links(db, archive, meta):
    """Stage evidence before technical rows; the caller owns the atomic DB replacement."""
    if not validate_fd_links_manifest(meta):
        return
    names = ",".join(FD_LINK_COLUMNS)
    placeholders = ",".join("?" for _ in FD_LINK_COLUMNS)
    block = meta["fd_stats_links"]
    tables, used = {}, set()
    count = 0
    with (archive / FD_LINK_FILE).open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if block["version"] == 2 and isinstance(row, dict):
                if count:
                    raise ValueError("fd 队名表必须在关联行之前")
                _read_alias_table(row, tables)
                continue
            if not isinstance(row, list) or len(row) != len(FD_LINK_COLUMNS):
                raise ValueError("fd 统计关联行字段无效")
            if block["version"] == 2:
                _expand_evidence(row, tables, used)
            try:
                db.execute(f"INSERT INTO fd_stats_links ({names}) VALUES ({placeholders})", row)
            except (sqlite3.DatabaseError, TypeError) as exc:
                raise ValueError("fd 统计关联行类型、身份或唯一性无效") from exc
            count += 1
    if len(tables) != block.get("alias_tables", 0) or used != tables.keys():
        raise ValueError("fd 队名表数量不符或存在未使用的表")
    if count != block["count"]:
        raise ValueError("fd 统计关联行数校验失败")
    validate_fd_links(db)
