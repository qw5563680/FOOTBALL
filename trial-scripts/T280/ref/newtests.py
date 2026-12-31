"""把新测试写进源码副本，并改老测试里该跟着改的三处。用法：newtests.py <源码>"""
import sys
from pathlib import Path
W = Path(sys.argv[1])
def sub(name, *pairs):
    p = W / name; t = p.read_text(encoding="utf-8")
    for old, new in pairs:
        assert t.count(old) == 1, (name, t.count(old), old[:80]); t = t.replace(old, new)
    p.write_text(t, encoding="utf-8")
sub("tests/test_t268_level_and_home.py",
 ("OFF = LevelParameters(half_life_days=730, level_sd=0.0, home_sd=0.0, open_sd=0.0)\n", "OFF = LevelParameters(half_life_days=730, level_sd=0.0, home_sd=0.0, open_sd=0.0, national_sd=0.0)\n"),
 ('''    eight = five | dict(level_sd=0.3, home_sd=0.0, open_sd=0.05)
    assert model.read_parameters(eight) == LevelParameters(**eight)
    assert asdict(model.read_parameters(eight)) == eight
''', '''    nine = five | dict(level_sd=0.3, home_sd=0.0, open_sd=0.05, national_sd=0.0)
    assert model.read_parameters(nine) == LevelParameters(**nine)
    assert asdict(model.read_parameters(nine)) == nine
'''),
 ('''    assert names == [*(name for name, _ in COORDINATES), "level_sd", "home_sd", "open_sd"]
''', '''    widths = ["level_sd", "home_sd", "open_sd", "national_sd"]
    assert names == [*(name for name, _ in COORDINATES), *widths]
'''),
 ('''    eight, five = asdict(LevelParameters()), asdict(Parameters())
''', '''    nine, five = asdict(LevelParameters()), asdict(Parameters())
'''),
 ('''_version(FULL_METRIC_PROFILE, eight))
''', '''_version(FULL_METRIC_PROFILE, nine))
'''),
 ('''    half = {key: value for key, value in eight.items() if key != "open_sd"}
    for profile, wrong in ((None, eight), (FULL_METRIC_PROFILE, half), (None, half)):
''', '''    half = {key: value for key, value in nine.items() if key != "open_sd"}
    for profile, wrong in ((None, nine), (FULL_METRIC_PROFILE, half), (None, half)):
'''))
