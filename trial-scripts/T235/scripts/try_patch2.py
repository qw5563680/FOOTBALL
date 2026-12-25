"""T235 试改法第二步（接 try_patch.py）：C51 的「隔满 24 小时」改成照程序自己的钟、记在状态文件里。
原因：存页面的时间戳用的是真钟（sources/base.py 第 78 行），测试里模拟的是 sfc_draws._now；两个钟比不到一块。
用法：try_patch2.py <副本根目录>
"""

import sys
from pathlib import Path

path = Path(sys.argv[1]) / "src/zucai/sfc_draws.py"
text = path.read_text(encoding="utf-8")
for old, new in [
    (
        '    latest, reads = _check_rows(archive)\n'
        '    again = sorted(\n'
        '        k\n'
        '        for k, row in latest.items()\n'
        '        if k in archive.rows\n'
        '        and _differs(row)\n'
        '        and reads[k] <= RECHECK_LIMIT\n'
        '        and now - datetime.fromisoformat(row["captured_at_utc"]) >= RECHECK_AFTER\n'
        '    )\n',
        '    latest, reads = _check_rows(archive)\n'
        '    due = site.setdefault("again", {})\n'
        '    again = sorted(\n'
        '        k\n'
        '        for k, row in latest.items()\n'
        '        if k in archive.rows\n'
        '        and _differs(row)\n'
        '        and reads[k] <= RECHECK_LIMIT\n'
        '        and (k not in due or datetime.fromisoformat(due[k]) <= now)\n'
        '    )\n',
    ),
    (
        '            archive.checks.append(_compare(archive.rows[key], record, evidence))\n',
        '            result = _compare(archive.rows[key], record, evidence)\n'
        '            archive.checks.append(result)\n'
        '            if _differs(result):\n'
        '                due[key] = (now + RECHECK_AFTER).isoformat()\n'
        '            else:\n'
        '                due.pop(key, None)\n',
    ),
]:
    assert text.count(old) == 1, old[:60]
    text = text.replace(old, new)
path.write_text(text, encoding="utf-8")
print("改了 sfc_draws.py 2 处")
