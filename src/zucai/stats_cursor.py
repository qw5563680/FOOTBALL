"""Read legacy technical cursors and persist verified per-source/league/season shards."""

import hashlib
import json
import re
from itertools import islice
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.sources.apif_stats import instant

CURSOR_FILE = "state/stats_backfill_cursor.json"
CURSOR_PARTS_PREFIX = "state/stats_backfill_cursor/"
CURSOR_PART_NAME = re.compile(r"(?:meta|(?:apif-[1-9][0-9]*|fd-[A-Z][A-Z0-9]*)-[0-9]{4})\.json")
MAX_CURSOR_PART_BYTES = 50_000_000
EMPTY_CIRCUIT_LIMIT = 10
_META = "meta.json"


def is_cursor_file(key):
    return isinstance(key, str) and (
        key == CURSOR_FILE
        or (
            key.startswith(CURSOR_PARTS_PREFIX)
            and CURSOR_PART_NAME.fullmatch(key.removeprefix(CURSOR_PARTS_PREFIX)) is not None
        )
    )


def empty_cursor():
    return dict(version=1, records={}, unsupported={})


def _shard_dir(path):
    return path.with_suffix("") if path.suffix else path.with_name(path.name + ".shards")


def cursor_files(path):
    """Return the recorded representation's paths, validating canonical file names."""
    path = Path(path)
    directory = _shard_dir(path)
    if path.is_symlink() or directory.is_symlink():
        raise ValueError("技术数据游标路径不能是符号链接")
    if path.exists():
        if directory.exists() or not path.is_file():
            raise ValueError("技术数据游标不能同时包含旧文件和分片")
        return (path,)
    if not directory.exists():
        return ()
    if not directory.is_dir():
        raise ValueError("技术数据游标分片目录无效")
    files = sorted(directory.iterdir())
    if directory / _META not in files or any(
        not CURSOR_PART_NAME.fullmatch(file.name) or file.is_symlink() or not file.is_file()
        for file in files
    ):
        raise ValueError("技术数据游标分片文件名或清单无效")
    return (directory / _META, *(file for file in files if file.name != _META))


def _scope_file(key, unit):
    parts = key.split(":", 3)
    if len(parts) != 4 or not parts[3]:
        raise ValueError(f"技术数据游标记录键范围无效：{key}")
    provider, league, season, _ = parts
    name = f"{provider}-{league}-{season}.json"
    if not CURSOR_PART_NAME.fullmatch(name) or any(
        field in unit and str(unit[field]) != value
        for field, value in (("provider", provider), ("league_id", league), ("season", season))
    ):
        raise ValueError(f"技术数据游标记录键范围无效：{key}")
    return name


def _validate_cursor(cursor):
    if (
        not isinstance(cursor, dict)
        or cursor.get("version") != 1
        or not isinstance(cursor.get("records"), dict)
        or not isinstance(cursor.get("unsupported"), dict)
        or not isinstance(cursor.get("empty_circuits", {}), dict)
    ):
        raise ValueError("技术数据游标格式无效")
    for key, record in cursor["records"].items():
        unit = record.get("unit") if isinstance(record, dict) else None
        if (
            not isinstance(key, str)
            or not isinstance(unit, dict)
            or unit.get("key") != key
            or type(record.get("attempts")) is not int
            or record["attempts"] < 0
            or type(record.get("batch_attempts", 0)) is not int
            or not 0 <= record.get("batch_attempts", 0) <= record["attempts"]
            or type(record.get("batch_empty", False)) is not bool
            or type(record.get("rejected_rows", 0)) is not int
            or record.get("rejected_rows", 0) < 0
        ):
            raise ValueError("技术数据游标记录无效")
        response_errors = record.get("response_errors", 0)
        last_response_error = record.get("last_response_error_utc")
        if (
            type(response_errors) is not int
            or not 0 <= response_errors <= record["attempts"]
            or bool(response_errors) != bool(last_response_error)
            or (response_errors and not record.get("last_attempt_utc"))
        ):
            raise ValueError("技术数据游标的回答出错计数无效")
        if last_response_error:
            instant(last_response_error)
        _scope_file(key, unit)
        if record.get("last_attempt_utc"):
            instant(record["last_attempt_utc"])
    for circuit in cursor.get("empty_circuits", {}).values():
        if not isinstance(circuit, dict):
            raise ValueError("技术数据熔断记录无效")
        ids = circuit.get("fixture_ids")
        tripped = circuit.get("tripped_utc")
        if (
            not isinstance(ids, list)
            or any(not isinstance(value, str) or not value for value in ids)
            or len(set(ids)) != len(ids)
            or len(ids) > EMPTY_CIRCUIT_LIMIT
            or (len(ids) == EMPTY_CIRCUIT_LIMIT) != bool(tripped)
        ):
            raise ValueError("技术数据熔断比赛清单无效")
        if tripped:
            instant(tripped)


def _unique_dict(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("技术数据游标含重复键")
    return result


def _checked_bytes(path):
    if path.stat().st_size >= MAX_CURSOR_PART_BYTES:
        raise ValueError(f"技术数据游标分片须小于 50 MB：{path.name}")
    return path.read_bytes()


def _load_split(meta_path, files):
    data = json.loads(_checked_bytes(meta_path), object_pairs_hook=_unique_dict)
    if not isinstance(data, dict) or data.keys() != {
        "format",
        "metadata",
        "records_position",
        "shards",
        "order",
    }:
        raise ValueError("技术数据游标分片清单无效")
    metadata, position, hashes, order = (
        data["metadata"],
        data["records_position"],
        data["shards"],
        data["order"],
    )
    if (
        data["format"] != 1
        or not isinstance(metadata, dict)
        or "records" in metadata
        or type(position) is not int
        or not 0 <= position <= len(metadata)
        or not isinstance(hashes, dict)
        or not isinstance(order, list)
        or hashes.keys() != {file.name for file in files}
    ):
        raise ValueError("技术数据游标分片清单不完整")
    shards = {}
    for file in files:
        raw = _checked_bytes(file)
        if hashlib.sha256(raw).hexdigest() != hashes[file.name]:
            raise ValueError(f"技术数据游标分片哈希不符：{file.name}")
        records = json.loads(raw, object_pairs_hook=_unique_dict)
        if not isinstance(records, dict) or not records:
            raise ValueError(f"技术数据游标分片格式无效：{file.name}")
        if any(_scope_file(key, {}) != file.name for key in records):
            raise ValueError(f"技术数据游标分片范围不符：{file.name}")
        shards[file.name] = iter(records.items())
    records = {}
    for block in order:
        if (
            not isinstance(block, list)
            or len(block) != 2
            or not isinstance(block[0], str)
            or block[0] not in shards
            or type(block[1]) is not int
            or block[1] < 1
        ):
            raise ValueError("技术数据游标记录顺序无效")
        name, count = block
        before = len(records)
        records.update(islice(shards[name], count))
        if len(records) - before != count:
            raise ValueError("技术数据游标记录顺序与分片不符")
    if any(next(shard, None) is not None for shard in shards.values()):
        raise ValueError("技术数据游标记录顺序缺少分片内容")
    items = list(metadata.items())
    items.insert(position, ("records", records))
    return dict(items)


def load_cursor(path):
    files = cursor_files(path)
    if not files:
        return empty_cursor()
    if files[0] == Path(path):
        cursor = json.loads(files[0].read_bytes())
    else:
        cursor = _load_split(files[0], files[1:])
    _validate_cursor(cursor)
    return cursor


def _serialize(value, name):
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    if len(raw) >= MAX_CURSOR_PART_BYTES:
        raise ValueError(f"技术数据游标分片须小于 50 MB：{name}")
    return raw


def _split_files(cursor):
    grouped, order = {}, []
    # Consecutive scope runs retain the original record order, including interleaving.
    for key, record in cursor["records"].items():
        name = _scope_file(key, record["unit"])
        grouped.setdefault(name, {})[key] = record
        if order and order[-1][0] == name:
            order[-1][1] += 1
        else:
            order.append([name, 1])
    bodies = {name: _serialize(records, name) for name, records in sorted(grouped.items())}
    bodies[_META] = _serialize(
        {
            "format": 1,
            "metadata": {key: value for key, value in cursor.items() if key != "records"},
            "records_position": list(cursor).index("records"),
            "shards": {name: hashlib.sha256(raw).hexdigest() for name, raw in bodies.items()},
            "order": order,
        },
        _META,
    )
    return bodies


def _replace_files(directory, pending, names):
    backup = pending.with_name("backup")
    backup.mkdir()
    adopted = []
    try:
        for name in names:
            destination = directory / name
            previous = backup / name if destination.exists() else None
            if previous:
                destination.replace(previous)
            adopted.append((destination, previous))
            replacement = pending / name
            if replacement.exists():
                replacement.replace(destination)
    except BaseException:
        for destination, previous in reversed(adopted):
            if previous:
                previous.replace(destination)
            else:
                destination.unlink(missing_ok=True)
        raise


def save_cursor(path, cursor):
    """Save a coherent split cursor inside the batch's isolated staging worktree."""
    path = Path(path)
    _validate_cursor(cursor)
    files = cursor_files(path)
    bodies = _split_files(cursor)
    directory = _shard_dir(path)
    previous = {file.name: file for file in files if file != path}
    changed = {
        name: raw
        for name, raw in bodies.items()
        if name not in previous or previous[name].read_bytes() != raw
    }
    removed = sorted(previous.keys() - bodies.keys())
    if not changed and not removed:
        return
    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".stats-cursor-", dir=directory.parent) as temporary:
        pending = Path(temporary) / "cursor"
        pending.mkdir()
        for name, raw in changed.items():
            (pending / name).write_bytes(raw)
        if files and files[0] != path:
            # The metadata is the commit marker for the changes within this staged worktree.
            data_files = sorted(set(changed) - {_META})
            order = (*data_files, *removed, *((_META,) if _META in changed else ()))
            _replace_files(directory, pending, order)
        else:
            pending.rename(directory)
            try:
                path.unlink(missing_ok=True)
            except OSError:
                directory.rename(pending)
                raise
