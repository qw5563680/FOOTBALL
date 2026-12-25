# 试改第四版：在第三版上加一条「开关只自动开、不自动关」。只改试改副本里的 stats_scope.py。
# 用法：mk_v4.py <试改副本根>
import sys
from pathlib import Path

path = Path(sys.argv[1]) / "src/zucai/stats_scope.py"
text = path.read_text(encoding="utf-8")


def swap(old, new):
    global text
    assert text.count(old) == 1, (text.count(old), old[:50])
    text = text.replace(old, new)


start = text.index("@cache\ndef _merged(root, sha256):")
end = text.index("def _directory(root):")
text = text[:start] + '''@cache
def _merged(root, sha256):
    """Per competition: the newest stored answer that can serve it, over the code-owned table.

    A coverage flag that the code-owned table or any stored answer has switched on stays on.
    """
    base = _catalogue(CATALOGUE_PATH)
    table = {part: dict(base[part]) for part in ("leagues", "season_windows")}
    names = approved_names()
    left, held = dict(names), None
    first = directory_original(root)[0]
    on = {
        (code, year, flag)
        for code, seasons in base["leagues"].items()
        for year, flags in seasons.items()
        for flag, value in flags.items()
        if value
    }
    for raw in _stored(root, first):
        try:
            content = raw.read_bytes()
            if raw == first and hashlib.sha256(content).hexdigest() != sha256:
                raise ValueError("接口目录原件 SHA 不一致")
            leagues, windows, bad = crop_each(content, names)
        except (OSError, ValueError, KeyError, TypeError):
            leagues, windows, bad = {}, {}, dict.fromkeys(names, "目录原件读不出来")
        for code in leagues:
            on.update(
                (code, year, flag)
                for year, flags in leagues[code].items()
                for flag, value in flags.items()
                if value
            )
            if code in left:
                table["leagues"][code] = {**base["leagues"].get(code, {}), **leagues[code]}
                table["season_windows"][code] = {
                    **base["season_windows"].get(code, {}),
                    **windows[code],
                }
                del left[code]
        held = bad if held is None else held
    kept = {}
    for code, year, flag in sorted(on):
        flags = table["leagues"].get(code, {}).get(year)
        if flags is not None and flags[flag] is False:
            table["leagues"][code] = {**table["leagues"][code], year: {**flags, flag: True}}
            kept.setdefault(code, []).append(f"{year}/{flag}")
    return table, held, kept


''' + text[end:]
swap('''        return _merged(str(root), found[1]) if found else (base, {})''',
     '''        return _merged(str(root), found[1]) if found else (base, {}, {})''')
swap('''        return base, {}
    try:''', '''        return base, {}, {}
    try:''')
swap('''        return base, dict.fromkeys(approved_names(), "目录指针读不出来")''',
     '''        return base, dict.fromkeys(approved_names(), "目录指针读不出来"), {}''')
swap('''def directory_held(root):
    """Competitions the newest stored answer could not serve, with the reason."""
    return _directory(root)[1]
''', '''def directory_held(root):
    """Competitions the newest stored answer could not serve, with the reason."""
    return _directory(root)[1]


def directory_kept_on(root):
    """Flags the newest stored answer switched off and this table keeps on, by competition."""
    return _directory(root)[2]
''')
path.write_text(text, encoding="utf-8")
print("ok")
