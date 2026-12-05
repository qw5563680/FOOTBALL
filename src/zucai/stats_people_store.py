"""Replay API-Football team people pages and read their cutoff-safe records."""

import hashlib
import json
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import inspect, select, update
from sqlalchemy.dialects.sqlite import insert

from zucai.models import CoachTenure, PeopleBase, PlayerTransfer, TeamSquadSnapshot
from zucai.sources.apif_stats import identifier, instant
from zucai.stats_people_identity import PeopleIdentity, annotate_team_ownership

PEOPLE_MODELS = (PlayerTransfer, TeamSquadSnapshot, CoachTenure)
PEOPLE_COLUMNS = {
    model.__tablename__: tuple(column.name for column in model.__table__.columns)
    for model in PEOPLE_MODELS
}
MAX_PEOPLE_PAGES = 5


def migrate_people(engine):
    with engine.begin() as connection:
        if not {"teams", "matches"} <= set(inspect(connection).get_table_names()):
            raise ValueError("球队人员数据需要已有球队与比赛库")
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        PeopleBase.metadata.create_all(connection)


def _objects(value, field):
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ValueError(f"人员响应 {field} 须为对象列表")
    return value


def _page(raw, endpoint, provider_team_id, page):
    identifier(provider_team_id)
    identifier(page)
    body = json.loads(raw) if isinstance(raw, (bytes, str)) else raw
    if (
        endpoint not in _PARSERS
        or not isinstance(body, dict)
        or body.get("get") != endpoint
        or body.get("errors") not in ({}, [])
    ):
        raise ValueError("人员响应端点不符或返回接口错误")
    params, paging = body.get("parameters"), body.get("paging")
    if (
        not isinstance(params, dict)
        or str(params.get("team")) != str(provider_team_id)
        or ("page" in params and str(params["page"]) != str(page))
        or not isinstance(paging, dict)
        or type(paging.get("current")) is not int
        or paging["current"] != page
        or type(paging.get("total")) is not int
        or paging["total"] < page
    ):
        raise ValueError("人员响应球队或页码与请求不符")
    rows = _objects(body.get("response"), "response")
    if type(body.get("results")) is not int or body["results"] != len(rows):
        raise ValueError("人员响应结果数与记录数不符")
    return rows, paging["total"]


def people_page_count(raw, *, endpoint, provider_team_id, page=1):
    """Verify the reply matches the requested team and page before reading its page count."""
    return _page(raw, endpoint, provider_team_id, page)[1]


def _digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _plain(value):
    return value if isinstance(value, str) and value.strip() else None


def _day(value):
    if not isinstance(value, str):
        raise ValueError("日期缺失")
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("日期格式不符")
    return day


def _optional_team(value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("转会球队格式不符")
    result = value.get("id")
    return identifier(result if result != "" else None, nullable=True)


def _transfer_rows(rows, _, rejected):
    for index, entry in enumerate(rows):
        player = entry.get("player")
        try:
            player_id = identifier(player.get("id") if isinstance(player, dict) else None)
        except ValueError:
            rejected.append({"record_key": f"player:{index}", "reason": "invalid_player_id"})
            continue
        for item_no, item in enumerate(_objects(entry.get("transfers"), "transfers")):
            try:
                day = _day(item.get("date"))
                teams = item.get("teams")
                if not isinstance(teams, dict):
                    raise ValueError("转会球队列表缺失")
                before, after = _optional_team(teams.get("out")), _optional_team(teams.get("in"))
                yield dict(
                    record_key=_digest([player_id, day.isoformat(), before, after]),
                    player_id=player_id,
                    player_name=_plain(player.get("name")),
                    transfer_date=item["date"],
                    from_provider_team_id=before,
                    to_provider_team_id=after,
                    type_text=_plain(item.get("type")),
                    api_updated=_plain(entry.get("update")),
                    suspicious_date=day.year < 1950,
                )
            except ValueError:
                rejected.append(
                    {"record_key": f"{player_id}:{item_no}", "reason": "invalid_transfer"}
                )


def _squad_rows(rows, team_id, rejected):
    if not rows:
        return
    if len(rows) != 1 or not isinstance(rows[0].get("team"), dict):
        raise ValueError("名单须为所请求球队的一份快照")
    team = rows[0]
    if identifier(team["team"].get("id")) != team_id:
        raise ValueError("名单响应球队与请求不符")
    for index, player in enumerate(_objects(team.get("players"), "players")):
        try:
            player_id = identifier(player.get("id"))
        except ValueError:
            rejected.append({"record_key": f"player:{index}", "reason": "invalid_player_id"})
            continue
        yield dict(
            record_key=f"player:{player_id}",
            player_id=player_id,
            player_name=_plain(player.get("name")),
            position=_plain(player.get("position")),
            shirt_number=player["number"] if type(player.get("number")) is int else None,
            age=player["age"] if type(player.get("age")) is int else None,
        )


def _career_rows(rows, _, rejected):
    for index, coach in enumerate(rows):
        try:
            coach_id = identifier(coach.get("id"))
        except ValueError:
            rejected.append({"record_key": f"coach:{index}", "reason": "invalid_coach_id"})
            continue
        for item_no, item in enumerate(_objects(coach.get("career"), "career")):
            try:
                team = item.get("team")
                if not isinstance(team, dict):
                    raise ValueError("缺少任期球队字段")
                provider_team_id = identifier(team.get("id"), nullable=True)
                provider_team_name = _plain(team.get("name"))
                start = _day(item.get("start")).isoformat()
                if "end" not in item:
                    raise ValueError("缺少任期结束字段")
                end = None if item["end"] in (None, "") else _day(item["end"]).isoformat()
                if end is not None and end < start:
                    raise ValueError("任期结束早于开始")
                yield dict(
                    record_key=_digest(
                        [
                            provider_team_id
                            if provider_team_id is not None
                            else provider_team_name,
                            coach_id,
                            start,
                            end,
                        ]
                    ),
                    provider_team_id=provider_team_id,
                    provider_team_name=provider_team_name,
                    coach_id=coach_id,
                    coach_name=_plain(coach.get("name")),
                    start_date=start,
                    end_date=end,
                )
            except ValueError:
                rejected.append(
                    {"record_key": f"{coach_id}:{item_no}", "reason": "invalid_coach_tenure"}
                )


_PARSERS = {"transfers": _transfer_rows, "players/squads": _squad_rows, "coachs": _career_rows}


def parse_people(raw, *, endpoint, provider_team_id, page=1):
    """Check the source envelope and decode valid rows plus rejected-record audit reasons."""
    rows, _ = _page(raw, endpoint, provider_team_id, page)
    rejected = []
    return list(_PARSERS[endpoint](rows, provider_team_id, rejected)), rejected


def _utc_day(day):
    return datetime.combine(day, time.min, UTC)


def _next_month(day):
    return _utc_day(date(day.year + (day.month == 12), day.month % 12 + 1, 1))


def _availability(row, captured, initial, bootstrap):
    transfer = "transfer_date" in row
    day = _day(row["transfer_date"] if transfer else row["start_date"])
    historic = bootstrap and day < initial.date()
    if transfer:
        earliest = _utc_day(day + timedelta(days=1))
        if historic:
            return earliest, "transfer_date_backfill"
        # A future/effective-today API schedule is not yet a completed transfer.
        return max(captured, earliest), "captured"
    if historic:
        return _next_month(day), "coach_month_backfill"
    return captured, "captured"


def _upsert_version(session, model, fields):
    new = (
        insert(model)
        .values(fields)
        .on_conflict_do_nothing(index_elements=["provider", "record_key"])
    )
    if session.execute(new).rowcount:
        return 1
    stamp = fields["captured_utc"].isoformat(timespec="microseconds").replace("+00:00", "Z")
    session.execute(
        update(model)
        .where(
            model.provider == fields["provider"],
            model.record_key == fields["record_key"],
            model.last_captured_utc < stamp,
        )
        .values(last_captured_utc=stamp)
    )
    return 0


def _versioned(session, endpoint, row, provenance, team_ids, initial, bootstrap):
    captured = provenance["captured_utc"]
    available, basis = _availability(row, captured, initial, bootstrap)
    fields = dict(
        **row,
        **provenance,
        last_captured_utc=captured,
        available_utc=available,
        availability_basis=basis,
    )
    if endpoint == "transfers":
        fields.update(
            from_team_id=team_ids.get(row["from_provider_team_id"]),
            to_team_id=team_ids.get(row["to_provider_team_id"]),
        )
        return _upsert_version(session, PlayerTransfer, fields)
    end = _day(row["end_date"]) if row["end_date"] else None
    fields.update(
        team_id=team_ids.get(row["provider_team_id"]),
        # A historical commencement cannot disclose a later end. Daily changes
        # also wait until the API evidence is captured and the end month is over.
        end_available_utc=(
            max(available, _next_month(end), captured)
            if end and not bootstrap
            else max(available, _next_month(end))
            if end
            else None
        ),
    )
    return _upsert_version(session, CoachTenure, fields)


def _store_squad(session, rows, provenance, team_id, local_id):
    stamp = provenance["captured_utc"]
    players = [row for row, _ in rows]
    content = _digest(players)
    statement = (
        select(TeamSquadSnapshot)
        .where(
            TeamSquadSnapshot.provider == "apif",
            TeamSquadSnapshot.provider_team_id == team_id,
            TeamSquadSnapshot.captured_utc <= stamp,
        )
        .order_by(TeamSquadSnapshot.captured_utc.desc())
        .limit(1)
    )
    previous = session.scalars(statement).first()
    common = dict(
        provider_team_id=team_id,
        team_id=local_id,
        content_sha256=content,
        captured_utc=stamp,
        available_utc=stamp,
        availability_basis="captured",
    )
    if previous and instant(previous.captured_utc) == stamp:
        if previous.content_sha256 != content:
            raise ValueError("同一采集时刻的名单快照冲突")
        return 0
    if previous and previous.content_sha256 == content:
        session.add(
            TeamSquadSnapshot(
                **common,
                record_key="snapshot",
                provider="apif",
                row_kind="unchanged",
                snapshot_ref_utc=previous.snapshot_ref_utc or previous.captured_utc,
                raw_sha256=provenance["raw_sha256"],
                raw_location=provenance["raw_location"],
            )
        )
        return 1
    if not rows:
        session.add(
            TeamSquadSnapshot(
                **common,
                record_key="snapshot",
                provider="apif",
                row_kind="empty",
                raw_sha256=provenance["raw_sha256"],
                raw_location=provenance["raw_location"],
            )
        )
        return 1
    session.add_all(
        TeamSquadSnapshot(
            **common,
            **row,
            row_kind="player",
            provider="apif",
            raw_sha256=origin["raw_sha256"],
            raw_location=origin["raw_location"],
        )
        for row, origin in rows
    )
    return len(rows)


def ingest_people_pages(
    session,
    pages,
    *,
    endpoint,
    provider_team_id,
    initial_capture_utc=None,
    bootstrap=False,
    team_ids=None,
):
    """Persist one checked team/endpoint observation from its exact archived page bytes."""
    team_ids = {} if team_ids is None else team_ids
    rows, rejected = {}, []
    pages = list(pages)
    if not 1 <= len(pages) <= MAX_PEOPLE_PAGES:
        raise ValueError("人员入库须包含 1 至 5 页原件")
    totals = set()
    origins = []
    for number, entry in enumerate(pages, 1):
        if entry.get("page", number) != number:
            raise ValueError("人员原件页码有重复或空缺")
        raw = entry["raw"]
        if not isinstance(raw, bytes) or hashlib.sha256(raw).hexdigest() != entry["raw_sha256"]:
            raise ValueError("人员原件 SHA256 不符")
        if not isinstance(entry.get("raw_location"), str) or not entry["raw_location"].strip():
            raise ValueError("人员原件位置缺失")
        stamp = instant(entry["captured_utc"])
        origin = dict(
            provider="apif",
            captured_utc=stamp,
            raw_sha256=entry["raw_sha256"],
            raw_location=entry["raw_location"],
        )
        origins.append(origin)
        response, total = _page(raw, endpoint, provider_team_id, number)
        totals.add(total)
        page_rejected = []
        for row in _PARSERS[endpoint](response, provider_team_id, page_rejected):
            key = row["record_key"]
            existing = rows.get(key)
            if existing and existing[0] != row and endpoint == "players/squads":
                raise ValueError("同一名单快照的球员重复且资料冲突")
            rows.setdefault(key, (row, origin))
        rejected.extend(dict(item, page=number) for item in page_rejected)
    total = max(totals)
    if len(totals) != 1 or len(pages) != min(MAX_PEOPLE_PAGES, total):
        raise ValueError("人员原件分页不完整或总页数不一致")
    final = max(origins, key=lambda origin: origin["captured_utc"])
    initial = (
        instant(initial_capture_utc)
        if initial_capture_utc is not None
        else origins[0]["captured_utc"]
    )
    if initial > min(origin["captured_utc"] for origin in origins):
        raise ValueError("首次人员采集晚于所提供原件")
    selected = [rows[key] for key in sorted(rows)]
    truncated = total > MAX_PEOPLE_PAGES
    if endpoint == "players/squads":
        inserted = (
            _store_squad(session, selected, final, provider_team_id, team_ids.get(provider_team_id))
            if not truncated and (selected or not rejected)
            else 0
        )
    else:
        inserted = sum(
            _versioned(session, endpoint, row, origin, team_ids, initial, bootstrap)
            for row, origin in selected
        )
    outcome = "partial" if truncated or rejected else "ok" if selected else "empty"
    return dict(
        outcome=outcome,
        records=len(selected),
        inserted=inserted,
        rejected=rejected,
        total_pages=total,
    )


def ingest_people(
    session,
    raw,
    *,
    endpoint,
    provider_team_id,
    captured_utc,
    raw_sha256,
    raw_location,
    page=1,
    initial_capture_utc=None,
    bootstrap=False,
    team_ids=None,
):
    return ingest_people_pages(
        session,
        [
            dict(
                raw=raw,
                page=page,
                captured_utc=captured_utc,
                raw_sha256=raw_sha256,
                raw_location=raw_location,
            )
        ],
        endpoint=endpoint,
        provider_team_id=provider_team_id,
        initial_capture_utc=initial_capture_utc,
        bootstrap=bootstrap,
        team_ids=team_ids,
    )


def people_as_of(session, cutoff, *, endpoint=None, aliases_path=None, identity=None):
    """Read cutoff-visible rows and add current owners without replacing frozen IDs."""
    if identity is not None and (identity.session is not session or aliases_path is not None):
        raise ValueError("人员球队依据须属于同一个读取会话")
    cutoff = instant(cutoff)
    by_endpoint = dict(zip(("transfers", "players/squads", "coachs"), PEOPLE_MODELS, strict=True))
    if endpoint is not None and endpoint not in by_endpoint:
        raise ValueError("未知球队人员端点")
    present = set(inspect(session.connection()).get_table_names()) & PEOPLE_COLUMNS.keys()
    if present and present != PEOPLE_COLUMNS.keys():
        raise ValueError("球队人员表不完整")
    result = {}
    for model in PEOPLE_MODELS if endpoint is None else (by_endpoint[endpoint],):
        table = model.__tablename__
        records = (
            session.scalars(select(model).where(model.available_utc < cutoff).order_by(model.id))
            if present
            else ()
        )
        visible = []
        for record in records:
            row = {column: getattr(record, column) for column in PEOPLE_COLUMNS[table]}
            if row.get("last_captured_utc") and instant(row["last_captured_utc"]) >= cutoff:
                captured = instant(row["captured_utc"])
                row["last_captured_utc"] = row["captured_utc"] if captured < cutoff else None
            if row.get("api_updated"):
                try:
                    update_clock = instant(row["api_updated"])
                except ValueError:
                    # A provider date without a time is only complete after that UTC day.
                    try:
                        update_clock = _utc_day(_day(row["api_updated"]) + timedelta(days=1))
                    except ValueError:
                        update_clock = cutoff
                if max(instant(row["captured_utc"]), update_clock) >= cutoff:
                    row["api_updated"] = None
            end = row.get("end_available_utc")
            if end and instant(end) >= cutoff:
                row.update(end_date=None, end_available_utc=None)
            visible.append(row)
        result[table] = visible
    if any(result.values()):
        resolver = (
            identity if identity is not None else PeopleIdentity(session, aliases_path=aliases_path)
        )
        for table, records in result.items():
            for row in records:
                annotate_team_ownership(resolver, table, row)
    return result if endpoint is None else result[by_endpoint[endpoint].__tablename__]
