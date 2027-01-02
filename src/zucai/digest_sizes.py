"""One digest line for data-branch files that are close to the publish size limit."""

import html
import os
from pathlib import Path

from zucai.archive_sizes import BLOCK_BYTES

NEAR_BYTES = BLOCK_BYTES * 4 // 5


def size_lines(archive):
    """Name every regular file at or above four fifths of the limit that blocks publishing."""
    root = Path(archive)
    near = []
    for folder, names, files in os.walk(root):
        if Path(folder) == root and ".git" in names:
            names.remove(".git")
        for name in files:
            path = Path(folder, name)
            if path.is_symlink():
                continue
            size = path.stat().st_size
            if size >= NEAR_BYTES:
                near.append((-size, path.relative_to(root).as_posix()))
    if not near:
        return []
    listed = "；".join(
        f"<code>{html.escape(key)}</code> {-size / 1e6:.1f} MB" for size, key in sorted(near)
    )
    limit = BLOCK_BYTES // 1_000_000
    head = f"数据分支有 {len(near)} 个文件快到 {limit} MB 的上限，过了这一班的数据就存不上去："
    return [f"{head}{listed}。"]
