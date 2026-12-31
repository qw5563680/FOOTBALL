"""T280 参考改法（在主干＋#609 上）：国家队之间单独放宽，不管男女老少。用法：edit2.py <源码>"""
import sys
from pathlib import Path
W = Path(sys.argv[1])
def sub(name, *pairs):
    p = W / name; t = p.read_text(encoding="utf-8")
    for old, new in pairs:
        assert t.count(old) == 1, (name, t.count(old), old[:80]); t = t.replace(old, new)
    p.write_text(t, encoding="utf-8")
G = "src/zucai/predict/goal_pricing/"
sub(G + "same_level_form.py", ('''    """Keep unknown, youth, women's and separate playoff competitions out of league form."""
    return _competition_kinds().get(league, "other")
''', '''    """Keep unknown, youth, women's and separate playoff competitions out of league form."""
    return _competition_kinds().get(league, "other")


@cache
def _registered_national_leagues():
    rows = load_categories(load_registry()).values()
    return frozenset(row["league"] for row in rows if row["category"].startswith("national/"))


def between_national_sides(league):
    """Senior, youth and women's sides alike. competition_kind only knows the senior men's."""
    return competition_kind(league) == "national" or league in _registered_national_leagues()
'''))
sub(G + "model.py",
 ('''    """The full version adds three pulls toward a shared level. Zero switches one off.

    The formal model keeps the five fields above, so its files and numbers stay as they are.
    """
''', '''    """The full version adds three pulls toward a shared level. Zero switches one off.

    National sides get a width of their own in place of shrink: they lie much further apart
    than clubs and play far fewer matches. Zero gives them the same width as the clubs.

    The formal model keeps the five fields above, so its files and numbers stay as they are.
    """
'''),
 ('''    open_sd: float = 0.1

    def __post_init__(self):
        super().__post_init__()
        widths = (self.level_sd, self.home_sd, self.open_sd)
''', '''    open_sd: float = 0.1
    national_sd: float = 0.6

    def __post_init__(self):
        super().__post_init__()
        widths = (self.level_sd, self.home_sd, self.open_sd, self.national_sd)
'''),
 ('''def _fit_level_strength(
    data, parameters, weights, level_sd, home_sd=0.0, open_sd=0.0, *, minimize=minimize
):
''', '''def _national_sides(data):
    """Mark the teams that mostly play between national sides.

    The provider files a few matches of a club among the friendlies. That club stays a club.
    """
    from zucai.predict.goal_pricing.same_level_form import between_national_sides

    leagues = sorted(data.league_index, key=data.league_index.get)
    national = np.array([between_national_sides(league) for league in leagues])
    # Every match has one row for each side's attack, so it counts once for either team.
    games = np.bincount(data.attack, minlength=len(data.team_index))
    return 2 * np.bincount(data.attack, national[data.leagues], len(games)) > games


def _fit_level_strength(
    data,
    parameters,
    weights,
    level_sd,
    home_sd=0.0,
    open_sd=0.0,
    national_sd=0.0,
    *,
    minimize=minimize,
):
'''),
 ('''    strength. The width of half their difference stays shrink / sqrt(2).
    """
''', '''    strength. The width of half their difference stays shrink / sqrt(2).

    With national_sd, the deviations of national sides have that width instead of shrink.
    """
'''),
 ('''    penalty = np.repeat([parameters.shrink**-2, group_penalty], [2 * n, 2 * g])
    home_penalty = home_sd**-2 if home_sd else 0.0
    open_penalty = (open_sd**-2 - 2 * parameters.shrink**-2) / 4 if open_sd else 0.0
''', '''    own = np.full(n, parameters.shrink**-2)
    if national_sd:
        own[_national_sides(data)] = national_sd**-2
    penalty = np.r_[own, own, np.full(2 * g, group_penalty)]
    home_penalty = home_sd**-2 if home_sd else 0.0
    open_penalty = (open_sd**-2 - 2 * own) / 4 if open_sd else np.zeros(n)
'''),
 ('''    curvature[: 2 * n] += open_penalty
''', '''    curvature[: 2 * n] += np.tile(open_penalty, 2)
'''),
 ('''        both = x[:n] + x[n : 2 * n]
        loss = weights @ (rates - goal * log_rate) + 0.5 * (prior @ x[:stop])
        loss += 0.5 * home_penalty * (gap @ gap) + 0.5 * open_penalty * (both @ both)
''', '''        both = x[:n] + x[n : 2 * n]
        pull = open_penalty * both
        loss = weights @ (rates - goal * log_rate) + 0.5 * (prior @ x[:stop])
        loss += 0.5 * home_penalty * (gap @ gap) + 0.5 * (pull @ both)
'''),
 ('''        gradient[:n] += open_penalty * both
        gradient[n : 2 * n] += open_penalty * both
''', '''        gradient[:n] += pull
        gradient[n : 2 * n] += pull
'''),
 ('''    open_sd = getattr(parameters, "open_sd", 0.0)
''', '''    open_sd = getattr(parameters, "open_sd", 0.0)
    national_sd = getattr(parameters, "national_sd", 0.0)
'''),
 ('''    if level_sd or home_sd or open_sd:
        strengths, groups, levels = _fit_level_strength(
            data, parameters, weights, level_sd, home_sd, open_sd, **options
        )
''', '''    if level_sd or home_sd or open_sd or national_sd:
        strengths, groups, levels = _fit_level_strength(
            data, parameters, weights, level_sd, home_sd, open_sd, national_sd, **options
        )
'''))
sub(G + "t164_selection.py",
 ('''    ("open_sd", (0.0, 0.05, 0.1, 0.15)),
)
''', '''    ("open_sd", (0.0, 0.05, 0.1, 0.15)),
    ("national_sd", (0.0, 0.4, 0.6, 0.8)),
)
'''),
 ('''        "open_sd",
    }
''', '''        "open_sd",
        "national_sd",
    }
'''))
sub(G + "t182_selection_audit.py",
 ('''    "open_sd": "缺截点前可用的历史赛果",
''', '''    "open_sd": "缺截点前可用的历史赛果",
    "national_sd": "不是国家队的比赛，或缺截点前可用的历史赛果",
'''),
 ('''        ("open_sd", "各队开放程度往平均收", 0.0),
''', '''        ("open_sd", "各队开放程度往平均收", 0.0),
        ("national_sd", "国家队之间的差距另外放宽", 0.0),
'''),
 ('''        "open_sd": bool(teams & clubs),
''', '''        "open_sd": bool(teams & clubs),
        "national_sd": bool(teams & clubs) and between_national_sides(target["league"]),
'''),
 ('''from zucai.predict.goal_pricing.t164_model import Trial
''', '''from zucai.predict.goal_pricing.same_level_form import between_national_sides
from zucai.predict.goal_pricing.t164_model import Trial
'''))
sub(G + "version_parameters.py", ('LEVEL_FIELDS = {"level_sd", "home_sd", "open_sd"}', 'LEVEL_FIELDS = {"level_sd", "home_sd", "open_sd", "national_sd"}'))
sub(G + "t164_report.py", ("并重新选长期实力的八个参数。", "并重新选长期实力的九个参数。"))
sub("docs/ARCHITECTURE.md",
 ("## T236 联赛水平分层、T268 主场和开放程度往平均收（正式模型不开）", "## T236 联赛水平分层、T268 主场和开放程度往平均收、T280 国家队另外放宽（正式模型不开）"),
 ('''完整版的参数类 `LevelParameters` 多三个宽度：`level_sd` 默认 0.5，`home_sd` 和 `open_sd` 默认 0.1，
0 表示关闭，由选参窗口挑选。三个都是 0 时，结果和正式模型逐位相同。
''', '''完整版的参数类 `LevelParameters` 多四个宽度：`level_sd` 默认 0.5，`home_sd` 和 `open_sd` 默认 0.1，
`national_sd` 默认 0.6。0 表示关闭，由选参窗口挑选。四个都是 0 时，结果和正式模型逐位相同。
'''),
 ('''一样宽，都是 `shrink` 除以根号二，而真实里各队差得多的是强弱。开了以后它按 `open_sd` 收缩，攻防之差的宽度不变。
''', '''一样宽，都是 `shrink` 除以根号二，而真实里各队差得多的是强弱。开了以后它按 `open_sd` 收缩，攻防之差的宽度不变。
`national_sd` 是国家队自己的宽度，用来代替 `shrink`，青年队和女子队也算。国家队之间差得比俱乐部大，一年又踢不了几场，
照 `shrink` 收缩会把差距压小。截点前看得到的比赛里，国家队赛事超过一半的队才算国家队。
接口的国际友谊赛里有零星几场是俱乐部的，那几家仍按 `shrink`。
'''),
 ("以及联赛水平分层、主场往平均收、开放程度往平均收的宽度。", "以及联赛水平分层、主场往平均收、开放程度往平均收和国家队自己的宽度。"))
