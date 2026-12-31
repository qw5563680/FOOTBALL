"""SQLite 连接、建表和事务边界。"""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import URL, Engine, create_engine, event, inspect
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from zucai.kickoff_moves import move_kickoff
from zucai.models import Base, Match


def read_only_engine(database: str | Path) -> Engine:
    """Open the static job snapshot read-only, including before query_only is set."""
    uri = Path(database).resolve(strict=True).as_uri() + "?mode=ro&immutable=1"
    return create_engine(
        URL.create("sqlite+pysqlite", database=str(database)),
        creator=lambda: sqlite3.connect(uri, uri=True),
    )


def get_engine(path: str | Path | None = None) -> Engine:
    database = str(path if path is not None else os.environ.get("ZUCAI_DB", "data/zucai.db"))
    if not database:
        raise ValueError("数据库路径不能为空")
    if database != ":memory:":
        file = Path(database).expanduser().resolve()
        file.parent.mkdir(parents=True, exist_ok=True)
        database = str(file)
    engine = create_engine(URL.create("sqlite+pysqlite", database=database))

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    return engine


def init_db(engine: Engine) -> None:
    # Historical SFC pages omit their old deadline. Migrate the legacy NOT NULL
    # column without inventing a timestamp; keep issue-match foreign keys intact.
    with engine.connect() as conn:
        tables = inspect(conn).get_table_names()
        if "sfc_issues" in tables and any(
            col["name"] == "sale_end_utc" and not col["nullable"]
            for col in inspect(conn).get_columns("sfc_issues")
        ):
            conn.commit()
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
            conn.commit()
            try:
                with conn.begin():
                    conn.exec_driver_sql("BEGIN IMMEDIATE")
                    conn.exec_driver_sql(
                        "CREATE TABLE sfc_issues_nullable "
                        "(issue_no VARCHAR PRIMARY KEY NOT NULL, sale_end_utc VARCHAR(27))"
                    )
                    conn.exec_driver_sql(
                        "INSERT INTO sfc_issues_nullable "
                        "SELECT issue_no, sale_end_utc FROM sfc_issues"
                    )
                    conn.exec_driver_sql("DROP TABLE sfc_issues")
                    conn.exec_driver_sql("ALTER TABLE sfc_issues_nullable RENAME TO sfc_issues")
                    if conn.exec_driver_sql("PRAGMA foreign_key_check").fetchone():
                        raise ValueError("期次迁移外键校验失败")
            finally:
                conn.exec_driver_sql("PRAGMA foreign_keys=ON")
                conn.commit()
    with engine.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        Base.metadata.create_all(conn)
        for table, columns in {
            "match_rounds": {"season": "INTEGER"},
            "sfc_issues": {
                "observed_utc": "VARCHAR(27)",
                "source_url": "VARCHAR",
                "raw_sha256": "VARCHAR",
                "date_basis": "VARCHAR",
                "snapshot": "JSON",
                "official_verification": "JSON",
            },
            "predictions": {"batch_id": "VARCHAR", "mode": "VARCHAR", "as_of_utc": "VARCHAR(27)"},
            "results": {"available_utc": "VARCHAR(27)", "available_source": "VARCHAR"},
            "matches": {
                "result_checked_utc": "VARCHAR(27)",
                "result_provider": "VARCHAR",
                "counterpart_id": "VARCHAR",
            },
        }.items():
            existing = {col["name"] for col in inspect(conn).get_columns(table)}
            for column, datatype in columns.items():
                if column not in existing:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {datatype}")
        # Older model databases have the full-time-only trigger with this name.
        trigger = conn.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type='trigger' AND name='result_correction_clock'"
        ).scalar()
        if trigger and "available_source" not in trigger:
            conn.exec_driver_sql("DROP TRIGGER result_correction_clock")
        conn.exec_driver_sql("""
            CREATE TRIGGER IF NOT EXISTS result_correction_clock
            AFTER UPDATE OF home_goals, away_goals, ht_home_goals, ht_away_goals ON results
            WHEN (NEW.home_goals IS NOT OLD.home_goals OR NEW.away_goals IS NOT OLD.away_goals
               OR NEW.ht_home_goals IS NOT OLD.ht_home_goals
               OR NEW.ht_away_goals IS NOT OLD.ht_away_goals)
               AND NEW.available_utc IS OLD.available_utc
            BEGIN
                UPDATE results SET available_utc=strftime('%Y-%m-%dT%H:%M:%f000Z','now'),
                    available_source='captured' WHERE match_id=NEW.match_id;
            END
        """)


def upsert_match(
    session: Session,
    *,
    match_id: str,
    writer=None,
    captured_utc=None,
    raw_sha256="",
    raw_location="",
    **fields: Any,
) -> Match:
    """Insert a complete fixture or update its supplied fields under the same source ID."""
    if not fields:
        raise ValueError("需要提供赛程字段")
    if "kickoff_utc" in fields:
        match = session.get(Match, match_id)
        move_kickoff(
            session,
            match,
            fields["kickoff_utc"],
            fields.get("status"),
            writer=writer,
            captured_utc=captured_utc,
            raw_sha256=raw_sha256,
            raw_location=raw_location,
        )
        if match is not None:
            del fields["kickoff_utc"]
            for name, value in fields.items():
                setattr(match, name, value)
            session.flush()
            session.refresh(match)
            return match
        if fields.get("source") == "jc":
            from zucai.sources.stored_page_links import stored_candidates

            candidates = stored_candidates(
                session,
                fields["league"],
                fields["kickoff_utc"],
                (fields["home_team_id"], fields["away_team_id"]),
            )
            if candidates:
                raise ValueError(f"{match_id} 与补存页场次可能重复，请核对 {candidates}")
        # A concurrent insert must fail rather than silently change an unobserved kickoff.
        return session.scalars(
            insert(Match).values(match_id=match_id, **fields).returning(Match)
        ).one()
    stmt = insert(Match).values(match_id=match_id, **fields)
    upsert = stmt.on_conflict_do_update(
        index_elements=[Match.match_id], set_={key: stmt.excluded[key] for key in fields}
    ).returning(Match)
    return session.scalars(upsert, execution_options={"populate_existing": True}).one()


@contextmanager
def session_scope(engine: Engine | None = None) -> Iterator[Session]:
    """Commit the unit of work on success and roll it back if an exception escapes."""
    owned = engine is None
    if engine is None:
        engine = get_engine()
    try:
        with Session(engine, expire_on_commit=False) as session, session.begin():
            yield session
    finally:
        if owned:
            engine.dispose()
