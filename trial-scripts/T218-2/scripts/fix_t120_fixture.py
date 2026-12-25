# 试改：T120 那个共用夹具，把「每一季都问伤停」的名单也限回原来 11 项（只改夹具，不改断言）。
# 用法：fix_t120_fixture.py <试改副本根>
import sys
from pathlib import Path

path = Path(sys.argv[1]) / "tests/test_t120_stats_batch.py"
text = path.read_text(encoding="utf-8")
old = '    monkeypatch.setattr(stats_scope, "catalogue_supports", legacy_supports)\n'
new = old + (
    '    monkeypatch.setattr(\n'
    '        stats_scope, "ALWAYS_INJURY_LEAGUES", stats_scope.LEGACY_INJURY_LEAGUES\n'
    '    )\n'
)
assert text.count(old) == 1
path.write_text(text.replace(old, new), encoding="utf-8")
print("ok")
