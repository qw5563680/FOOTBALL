# 把试改脚本从第二版改成第三版（只改脚本文本）。
import sys
from pathlib import Path
p = Path(sys.argv[1]); t = p.read_text(encoding="utf-8")
def rep(old, new, n=1):
    global t
    assert t.count(old) == n, (t.count(old), old[:70])
    t = t.replace(old, new)

rep("# T218-2 试改（第二版）", "# T218-2 试改（第三版）")
# 一、赛季表：一项一项认；这份认不了的往回找上一份
old_start = '''def approved_names(raw):'''
old_end = '''_CURRENT = None
'''
a, b = t.index(old_start), t.index(old_end)
t = t[:a] + '''def approved_names(registry=None):
    """Reviewed directory names by competition id."""
    entries = provider_entries("apif") if registry is None else registry["providers"]["apif"]
    return {code: entry["config"]["api_name"] for code, entry in entries.items()}


def crop_each(raw, names):
    """Crop one answer competition by competition, so an odd row holds only its own.

    Returns flags and windows of the competitions this answer can serve, and why not
    for each of the others.
    """
    crop_catalogue(raw, ())  # refuses anything but a complete successful answer
    document = json.loads(raw)
    found = {}
    for route in document["response"]:
        found.setdefault(str(route["league"]["id"]), []).append(route)
    leagues, windows, held = {}, {}, {}
    for code, name in names.items():
        routes = found.get(code, [])
        if len(routes) != 1:
            held[code] = "目录里重复" if routes else "目录里没有"
        elif routes[0]["league"].get("name") != name:
            held[code] = "目录名称与已核准映射不符，须人工核对"
        else:
            one = json.dumps({**document, "response": routes, "results": 1}).encode()
            try:
                part = crop_catalogue(one, {code})
            except (ValueError, KeyError, TypeError):
                held[code] = "目录里这项赛事的赛季读不出来"
            else:
                leagues[code] = part["leagues"][code]
                windows[code] = part["season_windows"][code]
    return leagues, windows, held


def _stored(root, first):
    """Stored answers: the pointer's first, then the others, newest first."""
    rest = []
    for meta in (Path(root) / "state/catalogue").glob("*/apif-meta.json"):
        raw = meta.with_name("apif-raw.json")
        if raw != first and raw.is_file():
            seen = json.loads(meta.read_bytes())["fetched_at_utc"]
            rest.append((seen.replace("Z", "+00:00"), raw.parent.name, raw))
    return [first, *(raw for _, _, raw in sorted(rest, reverse=True))]


@cache
def _merged(root, sha256):
    """Per competition: the newest stored answer that can serve it, over the code-owned table."""
    base = _catalogue(CATALOGUE_PATH)
    table = {part: dict(base[part]) for part in ("leagues", "season_windows")}
    left, held = approved_names(), None
    first = directory_original(root)[0]
    for raw in _stored(root, first):
        try:
            content = raw.read_bytes()
            if raw == first and hashlib.sha256(content).hexdigest() != sha256:
                raise ValueError("接口目录原件 SHA 不一致")
            leagues, windows, bad = crop_each(content, left)
        except (OSError, ValueError, KeyError, TypeError):
            leagues, windows, bad = {}, {}, dict.fromkeys(left, "目录原件读不出来")
        for code in leagues:
            table["leagues"][code] = {**base["leagues"].get(code, {}), **leagues[code]}
            table["season_windows"][code] = {
                **base["season_windows"].get(code, {}),
                **windows[code],
            }
            del left[code]
        held = bad if held is None else held
        if not left:
            break
    return table, held


def _directory(root):
    base = _catalogue(CATALOGUE_PATH)
    if root is None:
        return base, {}
    try:
        found = directory_original(root)
        return _merged(str(root), found[1]) if found else (base, {})
    except (OSError, ValueError, KeyError, TypeError) as exc:
        LOG.warning("接口目录读不出来，改用代码里那张赛季表：%s", type(exc).__name__)
        return base, dict.fromkeys(approved_names(), "目录指针读不出来")


def season_table(root=None):
    """The code-owned table, with the stored directory of this data root on top."""
    return _directory(root)[0]


def directory_held(root):
    """Competitions the newest stored answer could not serve, with the reason."""
    return _directory(root)[1]


''' + t[b:]
rep('''        .get(endpoint)
    )
''' if False else "\x00", "", 0)
p.write_text(t, encoding="utf-8")
