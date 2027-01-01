"""Verified API-Football competition identities for senior men's internationals."""

import hashlib
import json
from functools import cache
from pathlib import Path

from zucai.league_registry import load_registry

NATIONS = "欧国联"
RENAMED_NATIONAL_PREFIX = "apif:renamed-national:team:"
SCOPE_VERSION = "senior_men_apif_v1"
SCOPE_PATH = Path(__file__).resolve().parents[2] / "data/model/national_team_training.json"


@cache
def _scope():
    content = SCOPE_PATH.read_bytes()
    raw = json.loads(content)
    registry = load_registry()["providers"]["apif"]
    competitions = raw["competitions"]
    other_senior = raw["other_senior_competitions"]
    all_senior = {**{code: row["league"] for code, row in competitions.items()}, **other_senior}
    if (
        raw["schema_version"] != 1
        or set(competitions) & set(other_senior)
        or len(set(all_senior.values())) != len(all_senior)
        or all_senior.get("5") != NATIONS
        or any(type(row["official"]) is not bool for row in competitions.values())
        or any(registry.get(code, {}).get("status") != "verified" for code in competitions)
        or any(
            code not in registry
            or registry[code]["config"]["league"] != league
            or not registry[code].get("identity_national")
            for code, league in all_senior.items()
        )
    ):
        raise ValueError("成年男子国家队训练赛事配置不符合已核实的赛事清单")
    return competitions, all_senior, hashlib.sha256(content).hexdigest()


def senior_competitions():
    """Exact APIF competition number and project label for the 15 training competitions."""
    return {int(code): row["league"] for code, row in _scope()[0].items()}


def official_competitions():
    """Training competitions that can establish senior men's team eligibility."""
    return {int(code): row["league"] for code, row in _scope()[0].items() if row["official"]}


def jc_national_competitions():
    """Exact JC labels, including the generic senior international sale category."""
    return frozenset({"国际赛", "世预赛", *senior_competitions().values()})


def classified_senior_leagues():
    """Senior competitions are never treated as conflicting youth/women/club evidence."""
    return frozenset(_scope()[1].values())


def classified_senior_competitions():
    """Includes known senior competitions that supply no training or qualifying rows."""
    return {int(code): league for code, league in _scope()[1].items()}


def national_scope_sha256():
    return _scope()[2]
