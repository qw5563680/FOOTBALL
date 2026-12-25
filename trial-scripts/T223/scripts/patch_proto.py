import sys, pathlib
root = pathlib.Path(sys.argv[1])
def sub(rel, pairs):
    p = root / rel; s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        assert s.count(old) == 1, (rel, s.count(old), old[:60])
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("patched", rel, len(pairs))
sub("sources/apif_stats.py", [
 ('''        if any(v is not None and (type(v) is not int or v < 0) for v in (elapsed, extra)):
            raise ValueError("事件时间须为非负整数或 null")
        if not isinstance(raw.get("type"), str):
            raise ValueError("事件 type 缺失")
''', '''        # T223: a card with a negative minute was shown outside play; keep it, flagged.
        outside = (
            raw.get("type") == "Card"
            and type(elapsed) is int
            and elapsed < 0
            and (extra is None or (type(extra) is int and extra >= 0))
        )
        if not outside and any(
            v is not None and (type(v) is not int or v < 0) for v in (elapsed, extra)
        ):
            raise ValueError("事件时间须为非负整数或 null")
        if not isinstance(raw.get("type"), str):
            raise ValueError("事件 type 缺失")
'''),
 ('''        value["total_minute"] = None if elapsed is None else elapsed + (extra or 0)
''', '''        value["total_minute"] = None if elapsed is None or outside else elapsed + (extra or 0)
        if outside:
            value["outside_play"] = True
'''),
 ('''                else:
                    event = _events([row], identity)[0]
''', '''                elif skipped is not None and row.get("type") is None:
                    # T223: the source left this event without a type; skip it, audited.
                    skipped.append(
                        dict(
                            record_key=f"event:{index}:skip",
                            side=side,
                            role="event",
                            name=(row.get("player") or {}).get("name"),
                            number=None,
                            reason="事件没有类型",
                            comments=row.get("comments"),
                        )
                    )
                else:
                    event = _events([row], identity)[0]
'''),
 ('''    result, missing_ids = [], []
    seen, seen_players = set(), set()
    for row in rows:
''', '''    result, missing_ids = [], []
    seen, seen_players = set(), set()
    # T223: an id listed more than once names nobody for certain; skip every occurrence.
    listed = Counter()
    for row in rows:
        for field in ("startXI", "substitutes") if endpoint == "lineups" else ("players",):
            for player in row.get(field) or [] if isinstance(row, dict) else []:
                person = player.get("player") if isinstance(player, dict) else None
                pid = person.get("id") if isinstance(person, dict) else None
                if type(pid) is int and pid > 0:
                    listed[pid] += 1
    for row in rows:
'''),
 ('''            if type(pid) is not int or pid <= 0:
                skip_counts[role] += 1
                missing_ids.append(
                    dict(
                        record_key=f"{side}:{role}:skip:{position}",
                        side=side,
                        role=audit_role,
                        name=person.get("name"),
                        number=jersey,
                    )
                )
                continue
            if pid in seen_players:
                raise ValueError("阵容或球员重复")
''', '''            duplicated = type(pid) is int and listed[pid] > 1
            if type(pid) is not int or pid <= 0 or duplicated:
                skip_counts[role] += 1
                missing_ids.append(
                    dict(
                        record_key=f"{side}:{role}:skip:{position}",
                        side=side,
                        role=audit_role,
                        name=person.get("name"),
                        number=jersey,
                        **({"reason": "球员编号重复", "player_id": pid} if duplicated else {}),
                    )
                )
                continue
            if pid in seen_players:
                raise ValueError("阵容或球员重复")
'''),
])
sub("stats_storage.py", [
 ('''                    reason="球员没有供应商编号",
''', '''                    reason=player.get("reason", "球员没有供应商编号"),
'''),
 ('''            detail = {k: v for k, v in player.items() if k != "record_key"}
''', '''            detail = {k: v for k, v in player.items() if k not in ("record_key", "reason")}
'''),
])
sub("predict/goal_pricing/history.py", [
 ('''                if elapsed is None:
                    unknown_red_time = True
                else:
''', '''                if elapsed is None:
                    unknown_red_time = True
                elif elapsed < 0:
                    pass  # T223: shown outside play; nobody left the pitch.
                else:
'''),
])
sub("stats_probe.py", [
 ('''                or not isinstance(row.get("type"), str)
                or not row["type"].strip()
            ):
                return invalid
            has_data = True
''', '''                or row.get("type") is not None
                and (not isinstance(row["type"], str) or not row["type"].strip())
            ):
                return invalid
            has_data |= row.get("type") is not None  # T223: a typeless event is skipped later.
'''),
])
print("ok")
