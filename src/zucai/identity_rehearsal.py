"""Run the ordinary merger against a scratch database before any owner decision."""

import hashlib
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.identity_inventory import inventory
from zucai.sources.apif_move import TECHNICAL
from zucai.sources.apif_reconcile import reconcile


def key(row):
    return row["league"], row["provider_team_id"]


def match_ids(row):
    return sorted(m["match_id"] for m in row["matches"])


def active_copy(aliases, entries):
    """Only an ephemeral active view. No owner, signature or approval URL is invented."""
    result = {league: dict(items) for league, items in aliases.items()}
    for league, items in entries.items():
        for pid, entry in items.items():
            if entry["status"] != "proposed":
                raise ValueError("演练只接受待批准提案")
            result.setdefault(league, {})[pid] = dict(entry, status="auto_verified")
    return result


class _Trial:
    def __init__(self, aliases, rows):
        self.aliases = aliases
        self.digest = hashlib.sha256(json.dumps(aliases, sort_keys=True).encode()).hexdigest()
        self.moves = {}
        self.blocked = {}
        self.pending = set()
        # Use the unexcluded matches on the rows actually in this round of the trial.
        self.owners = defaultdict(dict)
        for row in rows:
            league, pid = key(row)
            for mid in match_ids(row):
                self.owners[league, mid][pid] = row.get("display_name") or row["canonical"]

    def record(self, plan):
        row = plan.row
        k = row["league"], row["team_id"]
        if k in self.moves:
            raise ValueError("演练同一行重复移动")
        self.moves[k] = dict(
            league=k[0],
            provider_team_id=k[1],
            provisional_team_row_id=plan.temporary.id,
            canonical_team_row_id=plan.target.id,
            match_ids=sorted(game.match_id for game in plan.games),
        )

    def finish(self, session, audits):
        session.flush()
        db = session.connection().connection.driver_connection
        self.pending = inventory(db, self.aliases).approved_pending
        for audit in audits:
            if audit["matches_rekeyed"]:
                continue
            source = json.loads(audit["alias_source"] or "{}")
            blocked = source.get("blocked_match_ids", [])
            reason = audit["reason"]
            if blocked:
                names = {}
                for mid in blocked:
                    names.update(self.owners[audit["league"], mid])
                games = ", ".join(blocked)
                if not names or audit["team_id"] in names:
                    reason = f"同一场核不了（{games}）{reason}"
                else:
                    who = "、".join(f"{names[pid]}／{pid}" for pid in sorted(names, key=int))
                    which = "那一行" if len(names) == 1 else "这些行"
                    reason = f"和 {who} 同组；{which}的 {games} 核不了（{reason}）"
            self.blocked[audit["league"], audit["team_id"]] = reason


def _differences(expected, actual):
    differences = []
    for league, pid in sorted(expected.keys() | actual.keys()):
        want = expected.get((league, pid))
        got = actual.get((league, pid))
        if want != got:
            differences.append(dict(league=league, provider_team_id=pid, expected=want, actual=got))
    return differences


def _expected(rows):
    return {
        key(row): dict(
            league=row["league"],
            provider_team_id=row["provider_team_id"],
            provisional_team_row_id=row["provisional_team_row_id"],
            canonical_team_row_id=row["canonical_team_row_id"],
            match_ids=match_ids(row),
        )
        for row in rows
    }


def rehearse(source, aliases, entries, proposed, previous, rejected):
    """Recheck the final list after removing blocked groups. Never save a trial."""
    with TemporaryDirectory(prefix="apif-identity-trial-") as temp:
        scratch = Path(temp) / "trial.db"
        with closing(sqlite3.connect(scratch)) as db:
            source.backup(db)
            # Only index the disposable copy. Moving a group looks up match IDs,
            # then the deletion check looks for any remaining reference by team.
            if proposed or previous:
                for model in TECHNICAL:
                    name = model.__table__.name
                    for column in ("match_id", "team_id"):
                        db.execute(
                            f"CREATE INDEX IF NOT EXISTS trial_{name}_{column} ON {name}({column})"
                        )
        while True:
            trial = _Trial(active_copy(aliases, entries), proposed + previous)
            reconcile(scratch, "preview", _preview=trial)
            withdrawn = [r for r in proposed if key(r) in trial.blocked]
            if not withdrawn:
                break
            for row in withdrawn:
                league, pid = key(row)
                rejected.append(dict(row, reason=trial.blocked[league, pid]))
                proposed.remove(row)
                del entries[league][pid]
                if not entries[league]:
                    del entries[league]

    expected = _expected(proposed + previous)
    differences = _differences(expected, trial.moves)
    for item in differences:
        k = key(item)
        item["reason"] = trial.blocked.get(k, "演练实改与清单不符")
    return dict(
        applied=list(trial.moves.values()),
        differences=differences,
        approved_pending_after=len(trial.pending),
        pending_provider_ids=sorted(trial.pending),
    )


def collisions(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["league"], row["canonical_team_row_id"]].append(key(row))
    return {k for keys in groups.values() if len(keys) > 1 for k in keys}
