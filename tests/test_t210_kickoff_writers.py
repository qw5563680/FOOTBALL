"""Every match writer must be visible here, including insert-only entry points."""

import ast
import re
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "src/zucai"
WRITERS = Counter(
    {
        ("sources/sporttery.py", "save_schedule", "upsert_match"): 1,
        ("jc_fixture_backup.py", "reconcile_excluded", "upsert_match"): 1,
        ("jc_fixture_backup.py", "collect_backup", "upsert_match"): 1,
        ("sources/results.py", "reconcile_backup", "upsert_match"): 1,
        ("sources/results.py", "apply_result", "upsert_match"): 1,
        ("sources/apif_ingest.py", "_persist", "upsert_match"): 1,
        ("sources/fdorg_ingest.py", "_persist", "upsert_match"): 1,
        ("sources/sfc.py", "_map_fixture", "move_kickoff"): 1,
        ("db.py", "upsert_match", "move_kickoff"): 1,
        ("kickoff_moves.py", "schedule_observation", "move_kickoff"): 1,
        ("db.py", "upsert_match", "insert"): 2,
        ("kickoff_moves.py", "move_kickoff", "match.kickoff_utc"): 1,
        ("kickoff_moves.py", "move_kickoff", "index.kickoff_utc"): 1,
        ("stats_context.py", "_follow_kickoff", "index.kickoff_utc"): 1,
        ("stats_link.py", "link_fixtures", "index_row.kickoff_utc"): 1,
        ("sources/sfc.py", "_map_fixture", "Match"): 2,
        ("sale_first_fixtures.py", "add_sale_first_fixtures", "Match"): 1,
        # Two team columns only; the kickoff never changes there.
        ("team_corrections.py", "_correct", "UPDATE matches"): 1,
    }
)


class Writes(ast.NodeVisitor):
    def __init__(self):
        self.found = Counter()
        self.function = None

    def scan(self, name, source):
        self.name = name
        self.aliases = {}
        self.visit(ast.parse(source, filename=name))

    def visit_ImportFrom(self, node):
        for entry in node.names:
            if entry.asname:
                self.aliases[entry.asname] = entry.name

    def record(self, kind):
        self.found[self.name, self.function, kind] += 1

    def visit_FunctionDef(self, node):
        saved, self.function = self.function, node.name
        self.generic_visit(node)
        self.function = saved

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node):
        name = getattr(node.func, "id", getattr(node.func, "attr", None))
        name = self.aliases.get(name, name)
        if name in ("move_kickoff", "upsert_match", "Match"):
            self.record(name)
            if name != "Match":
                supplied = {
                    k.arg
                    for k in node.keywords
                    if not isinstance(k.value, ast.Constant) or k.value.value
                }
                assert {"writer", "captured_utc", "raw_sha256", "raw_location"} <= supplied, (
                    self.name,
                    node.lineno,
                )
        if (
            name in ("update", "insert")
            and node.args
            and ast.unparse(node.args[0]).split(".")[-1] == "Match"
        ):
            self.record(name)
        if (
            name == "setattr"
            and len(node.args) > 1
            and getattr(node.args[1], "value", None) == "kickoff_utc"
        ):
            self.record(name)
        if name == "values" and any(k.arg == "kickoff_utc" for k in node.keywords):
            self.record("values")
        self.generic_visit(node)

    def visit_Attribute(self, node):
        if isinstance(node.ctx, ast.Store) and node.attr == "kickoff_utc":
            self.record(ast.unparse(node))
        self.generic_visit(node)

    def visit_Constant(self, node):
        if isinstance(node.value, str) and re.search(
            r'\bUPDATE\s+(?:OR\s+\w+\s+)?(?:main\.)?["\x60\[]?matches\b', node.value, re.I
        ):
            self.record("UPDATE matches")


def test_known_writers_only():
    visitor = Writes()
    for path in ROOT.rglob("*.py"):
        visitor.scan(path.relative_to(ROOT).as_posix(), path.read_bytes())
    assert visitor.found == WRITERS


@pytest.mark.parametrize(
    "extra",
    [
        "upsert_match(s, kickoff_utc=when)",
        "db.upsert_match(s,kickoff_utc=when,writer=w,captured_utc=t,raw_sha256=h,raw_location=p)",
        "game.kickoff_utc = when",
        "db.execute('UPDATE matches SET kickoff_utc=?')",
    ],
)
def test_detect_new_writer(extra):
    visitor = Writes()
    visitor.found.update(WRITERS)
    with pytest.raises(AssertionError):
        visitor.scan("extra.py", extra)
        assert visitor.found == WRITERS
