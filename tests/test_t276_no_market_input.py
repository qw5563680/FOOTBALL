"""Market data can be used for comparisons, never as a team model input."""

import ast
import re
from importlib.util import resolve_name
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "src/zucai/predict/goal_pricing"
# Only scoring and post-prediction display may use the ORM models.
MODEL_USERS = {"evaluation.py", "formal.py"}
# Exam comparisons and the two lists of forbidden inputs.
TABLE_USERS = {"exam_extras.py", "exam_handicap.py", "t164_report.py", "version_parameters.py"}
MARKET_MODELS = {"Odds", "ClosingOdds"}


def _model_uses(tree, package):
    modules = {"zucai.models"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            for item in node.names:
                if module == "zucai.models" and item.name in MARKET_MODELS | {"*"}:
                    yield item.lineno, item.name
                if module == "zucai" and item.name == "models":
                    modules.add(item.asname or item.name)
        elif isinstance(node, ast.Import):
            for item in node.names:
                if item.name == "zucai.models" and item.asname:
                    modules.add(item.asname)
                if item.name == "zucai" and item.asname:
                    modules.add(f"{item.asname}.models")
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in MARKET_MODELS:
            if ast.unparse(node.value) in modules:
                yield node.lineno, node.attr


def _check_inputs(root):
    violations = []
    for path in sorted(root.rglob("*.py")):
        name = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if name not in MODEL_USERS:
            package = ".".join(("zucai.predict.goal_pricing", *path.parent.relative_to(root).parts))
            violations.extend(
                f"{name}:{line} 引入了 {item}" for line, item in _model_uses(tree, package)
            )
        if name not in TABLE_USERS:
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and re.search(r"\bclosing_odds\b", node.value, re.I)
                ):
                    violations.append(f"{name}:{node.lineno} 出现了 closing_odds")
    assert not violations, "请先看 AGENTS.md 的「市场信息的使用」\n" + "\n".join(violations)


def test_market_data_stays_out_of_team_models():
    _check_inputs(ROOT)


@pytest.mark.parametrize(
    "extra",
    [
        "from zucai.models import Odds as Prices",
        "from zucai.models import ClosingOdds",
        "from ....models import ClosingOdds",
        "import zucai.models as db\nprices = db.Odds",
        "from zucai import models\nprices = models.ClosingOdds",
        "query = 'SELECT * FROM closing_odds'",
    ],
)
def test_an_extra_file_is_reported(tmp_path, extra):
    folder = tmp_path / "new"
    folder.mkdir()
    (folder / "features.py").write_text(extra, encoding="utf-8")
    with pytest.raises(AssertionError, match=r"(?s)AGENTS\.md.*市场信息的使用.*new/features\.py"):
        _check_inputs(tmp_path)
