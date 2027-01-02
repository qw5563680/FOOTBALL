"""T300: the digest names data-branch files that are close to the publish size limit."""

import os
from datetime import UTC, datetime

from test_daily_digest import digest_archive as digest_archive
from zucai.archive_sizes import BLOCK_BYTES
from zucai.daily_digest import generate
from zucai.digest_sizes import NEAR_BYTES, size_lines

NOW = datetime(2026, 11, 3, 10, tzinfo=UTC)


def sparse(path, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    os.truncate(path, size)


def test_nothing_is_said_below_four_fifths_of_the_limit(tmp_path):
    assert NEAR_BYTES == 76_000_000 and BLOCK_BYTES == 95_000_000
    sparse(tmp_path / "state" / "a.jsonl", NEAR_BYTES - 1)
    assert size_lines(tmp_path) == []


def test_near_files_are_named_largest_first_with_their_size(tmp_path):
    sparse(tmp_path / "state" / "a.jsonl", NEAR_BYTES)
    sparse(tmp_path / "state" / "audit" / "b_&c.csv", 90_000_000)
    sparse(tmp_path / "small.csv", 10)
    assert size_lines(tmp_path) == [
        "数据分支有 2 个文件快到 95 MB 的上限，过了这一班的数据就存不上去："
        "<code>state/audit/b_&amp;c.csv</code> 90.0 MB；<code>state/a.jsonl</code> 76.0 MB。"
    ]


def test_only_the_git_folder_at_the_top_is_left_out(tmp_path):
    sparse(tmp_path / ".git" / "objects" / "pack.bin", 90_000_000)
    assert size_lines(tmp_path) == []
    sparse(tmp_path / "state" / ".git" / "kept.bin", NEAR_BYTES)
    assert size_lines(tmp_path) == [
        "数据分支有 1 个文件快到 95 MB 的上限，过了这一班的数据就存不上去："
        "<code>state/.git/kept.bin</code> 76.0 MB。"
    ]


def test_a_link_to_a_large_file_is_not_counted(tmp_path):
    sparse(tmp_path / "outside.bin", 90_000_000)
    archive = tmp_path / "archive"
    archive.mkdir()
    (archive / "link.bin").symlink_to(tmp_path / "outside.bin")
    assert size_lines(archive) == []


def test_digest_carries_the_line_only_when_a_file_is_near(digest_archive, tmp_path):
    before = generate(digest_archive, tmp_path / "one", now=NOW, run_id="offline-1").read_text()
    assert "快到 95 MB 的上限" not in before
    sparse(digest_archive / "extra" / "near.bin", NEAR_BYTES)
    after = generate(digest_archive, tmp_path / "two", now=NOW, run_id="offline-1").read_text()
    line = (
        "数据分支有 1 个文件快到 95 MB 的上限，过了这一班的数据就存不上去："
        "<code>extra/near.bin</code> 76.0 MB。"
    )
    assert [x for x in after.splitlines() if x not in before.splitlines()] == [line]
