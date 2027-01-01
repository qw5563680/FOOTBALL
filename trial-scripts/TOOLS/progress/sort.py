"""Progress piles for the owner's page: the 114 numbered items of the master list plus items added later.

Usage: python3 -I sort.py <master-list.md>
The master list is the body of the comment that numbers the items 1..114. Struck-through items are done.
Everything else is sorted by the tables below; edit the tables when an item moves, then rerun.
"""

import re
import sys

PILES = [
    ("A", "做完"),
    ("B", "装上了，等看结果"),
    ("C", "程序写好了，在审或等点合并"),
    ("D", "单子写好，等写程序或在写"),
    ("E", "单子还没写"),
    ("F", "等你批名单"),
    ("G", "等你拿主意"),
    ("H", "先查原因"),
    ("I", "上线前最后几步"),
    ("J", "先放下"),
]
# 2027-01-02 03:40 Beijing. A = merged and receipt posted (or nothing left to accept).
OLD = {
    "A": [24, 26, 29, 30, 34, 36, 37, 38, 52, 54, 55, 58, 60, 71, 108, 110, 111],
    "B": [1, 3, 5, 7, 9, 11, 14, 17, 18, 19, 22, 27, 48, 49, 56, 57, 97, 99, 101, 102, 105, 109, 112, 113],
    "C": [28, 31, 50],
    "D": [],
    "E": [35, 39, 41, 42, 43, 45, 53],
    "F": [15, 32, 61, 64, 95],
    "G": [40, 47, 66, 68, 72, 73, 74, 75, 77, 78, 114],
    "H": [86, 89],
    "I": [90, 91, 92, 93, 94, 96],
    "J": [106],
}
# Added after the master list was last edited (2026-12-31 13:44); reports-only work is left out as before.
NEW = {
    "A": ["T289 #660", "T293 #667"],
    "B": ["T284 #636", "T287 #652", "T290 #659"],
    "C": ["T291 #662", "T295 #668", "T296 #672", "T297 #671", "T298 #675"],
    "D": ["T294", "T263-4 #676", "T300 #677"],
    "E": ["T299", "exam memory"],
}


def main(path):
    items = {}
    for line in open(path, encoding="utf-8").read().split("\n"):
        m = re.match(r"^(\d+)\\?\. (.*)", line)
        if m:
            items[int(m.group(1))] = m.group(2)
    assert sorted(items) == list(range(1, 115)), len(items)
    struck = {n for n, text in items.items() if text.startswith("~~")}
    placed = [n for pile in OLD.values() for n in pile]
    assert len(placed) == len(set(placed)) and not set(placed) & struck
    assert set(placed) | struck == set(items), sorted(set(items) - set(placed) - struck)
    total_old = total_new = 0
    for key, name in PILES:
        old = len(OLD.get(key, [])) + (len(struck) if key == "A" else 0)
        new = len(NEW.get(key, []))
        total_old += old
        total_new += new
        print(f"{key} {name}: {old} + {new} = {old + new}")
    print(f"total {total_old} + {total_new} = {total_old + total_new}")


if __name__ == "__main__":
    main(sys.argv[1])
