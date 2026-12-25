"""T235 试改法第四步（接 try_patch3.py）。审查窗口 12-25 看单子时指出的两处，在副本上补上再试：
1. C51：到点重读的那一次页没读全时，老办法会把这一期排回队列、每班都读，次数也管不住。
   改成：重读的次数和下一次能读的时刻都记在状态文件里；读全没读全都算一次、都隔满 24 小时。
2. C63：这一班手上带的成绩单不是当天的（周五补出以前某一周的），改成看存档里当天的那一份。
不是交付的代码。用法：try_patch4.py <副本根目录>
"""

import sys
from pathlib import Path

root = Path(sys.argv[1])


def patch(relative, pairs):
    path = root / relative
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        assert text.count(old) == 1, (relative, text.count(old), old[:50])
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")
    print("改了", relative, len(pairs), "处")


patch(
    "src/zucai/sfc_draws.py",
    [
        (
            "    due = site.setdefault(\"again\", {})\n"
            "    again = sorted(\n"
            "        k\n"
            "        for k, row in latest.items()\n"
            "        if k in archive.rows\n"
            "        and _differs(row)\n"
            "        and reads[k] <= RECHECK_LIMIT\n"
            "        and (k not in due or datetime.fromisoformat(due[k]) <= now)\n"
            "    )\n",
            "    due = site.setdefault(\"again\", {})\n"
            "    again = sorted(\n"
            "        k\n"
            "        for k, row in latest.items()\n"
            "        if k in archive.rows\n"
            "        and _differs(row)\n"
            "        and due.get(k, {}).get(\"tries\", 0) < RECHECK_LIMIT\n"
            "        and (k not in due or datetime.fromisoformat(due[k][\"after\"]) <= now)\n"
            "    )\n",
        ),
        (
            "        queue.remove(key)\n"
            "        if record:\n"
            "            result = _compare(archive.rows[key], record, evidence)\n"
            "            archive.checks.append(result)\n"
            "            if _differs(result):\n"
            "                due[key] = (now + RECHECK_AFTER).isoformat()\n"
            "            else:\n"
            "                due.pop(key, None)\n"
            "            site.get(\"incomplete\", {}).pop(key, None)\n"
            "        else:\n"
            "            site.setdefault(\"incomplete\", {})[key] = parsed.get(\"result\", \"字段不齐\")\n"
            "            queue.append(key)\n",
            "        queue.remove(key)\n"
            "        tries = due.get(key, {}).get(\"tries\", 0) + (key in again)\n"
            "        wait = {\"after\": (now + RECHECK_AFTER).isoformat(), \"tries\": tries}\n"
            "        if record:\n"
            "            result = _compare(archive.rows[key], record, evidence)\n"
            "            archive.checks.append(result)\n"
            "            if _differs(result):\n"
            "                due[key] = wait\n"
            "            else:\n"
            "                due.pop(key, None)\n"
            "            site.get(\"incomplete\", {}).pop(key, None)\n"
            "        else:\n"
            "            site.setdefault(\"incomplete\", {})[key] = parsed.get(\"result\", \"字段不齐\")\n"
            "            if key in again:\n"
            "                due[key] = wait\n"
            "            else:\n"
            "                queue.append(key)\n",
        ),
    ],
)
patch(
    "src/zucai/daily_digest.py",
    [
        (
            "        weekly_scorecard = weekly_scorecard or current_card(archive, today)\n",
            "        if not digest_card(archive, weekly_scorecard, today):\n"
            "            weekly_scorecard = current_card(archive, today)\n",
        ),
    ],
)
