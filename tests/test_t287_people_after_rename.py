"""T287: people rows keep their club after an owner-approved rename of that club."""

import json
import sqlite3

import pytest

from test_apif_reconcile import seed as ordinary_seed  # noqa: F401

NEW = "合成甲官方名"
RENAME = "https://github.com/qw5563680/FOOTBALL/pull/646"


def _rename_team(db, team, *, keep_old_name=True):
    """What the daily rename step does: new name, old name kept as an alias."""
    with sqlite3.connect(db) as conn:
        old, names = conn.execute("SELECT name,aliases FROM teams WHERE id=?", (team,)).fetchone()
        names = [*json.loads(names), *([old] if keep_old_name else [])]
        conn.execute(
            "UPDATE teams SET name=?, aliases=? WHERE id=?",
            (NEW, json.dumps(names, ensure_ascii=False), team),
        )


def _rename_entries(path, provider):
    """One provider id carries one canonical name, so every entry follows the rename."""
    aliases = json.loads(path.read_bytes())
    entries = [league[str(provider)] for league in aliases.values() if str(provider) in league]
    for entry in entries:
        if entry.get("status") == "approved":
            entry.update(canonical=NEW, approval_pr=[entry["approval_pr"], RENAME])
    path.write_text(json.dumps(aliases, ensure_ascii=False))
    return len(entries)


def _people_case(request, old_row):
    from test_t155_people_identity import _people, _snapshot, _start_ordinary, _teams

    case = _start_ordinary(request.getfixturevalue("ordinary_seed"))
    database, aliases, change, provider, old, new, other, other_old, other_new, league = case
    audit = _people(
        database,
        provider=provider,
        old=old if old_row else None,
        second=other,
        second_local=other_old,
        league=league,
    )
    change(database, "t287")

    def owners():
        return _teams(_snapshot(database, audit, aliases)[0])

    assert owners() == (new, other_new, new, new)
    return database, aliases, provider, new, other_new, owners


@pytest.mark.parametrize("entry_too", [False, True])
@pytest.mark.parametrize("old_row", [True, False])
def test_people_keep_their_club_after_rename(request, old_row, entry_too):
    database, aliases, provider, new, other_new, owners = _people_case(request, old_row)
    _rename_team(database, new)
    if entry_too:
        assert _rename_entries(aliases, provider) == 3
    assert owners() == (new, other_new, new, new)


def test_people_need_the_approved_name_among_the_club_names(request):
    database, _, _, new, other_new, owners = _people_case(request, False)
    _rename_team(database, new, keep_old_name=False)
    assert owners() == (None, other_new, None, None)
