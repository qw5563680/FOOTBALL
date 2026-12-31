"""Reproduce the T279 registration of 42 competitions between countries, offline."""

import argparse
import hashlib
import json
import logging
from pathlib import Path

from zucai.identity_categories import PATH, load_categories
from zucai.league_registry import REGISTRY_PATH, load_registry
from zucai.national_team_scope import SCOPE_PATH

LOG = logging.getLogger(__name__)
CATALOGUE = "state/catalogue/51867779286-1/apif-raw.json"
SHA256 = "3394199a4a1b37f41a0031464ee1f18b82f7371f305f0ed395896af1dfe79b3f"
NATIONS = {
    "24": "东南亚锦标赛",
    "25": "海湾杯",
    "28": "南亚锦标赛",
    "29": "世预赛非洲区",
    "31": "世预赛中北美区",
    "33": "世预赛大洋洲区",
    "35": "亚洲杯预选赛",
    "36": "非洲杯预选赛",
    "536": "中北美国家联赛",
    "806": "大洋洲国家杯",
    "849": "波罗的海杯",
    "858": "金杯赛预选赛",
    "859": "南部非洲杯",
    "860": "阿拉伯杯",
    "913": "欧美杯",
    "1008": "中亚杯",
    "1038": "泰王杯",
    "1169": "东亚锦预选赛",
    "1207": "中北美系列赛",
    "1247": "国际足联东盟杯",
}
# A club's country must belong to the federation, unless the cup mixes federations.
CLUBS = {
    "CONMEBOL": {"11": "南美杯", "541": "南美优胜者杯"},
    "CAF": {
        "12": "非洲冠军联赛",
        "20": "非洲联合会杯",
        "533": "非洲超级杯",
        "869": "东中非俱乐部杯",
        "1043": "非洲足球联赛",
    },
    "CONCACAF": {
        "534": "加勒比俱乐部盾",
        "772": "美墨联赛杯",
        "856": "加勒比俱乐部锦标赛",
        "885": "美墨冠军杯",
        "1028": "中美洲俱乐部杯",
    },
    "OFC": {"27": "大洋洲冠军联赛", "1214": "大洋洲职业联赛"},
    "AFC": {
        "1089": "阿联酋卡塔尔超级盾",
        "1123": "阿联酋卡塔尔超级杯",
        "1129": "东盟俱乐部锦标赛",
        "1132": "亚洲挑战联赛",
        "1162": "海湾冠军联赛",
    },
    None: {"768": "阿拉伯俱乐部冠军杯", "1024": "欧美俱乐部挑战赛", "1186": "世俱杯附加赛"},
}


def _entries(item, code, name, **geography):
    league, country = item["league"], item["country"]["name"]
    if country != "World" or league["type"] != "Cup":
        raise ValueError(f"{code} 在目录里不是国际赛事")
    route = dict(
        status="verified",
        mode="import",
        groups=["B"],
        relevant=True,
        daily=False,
        backfill=True,
        technical=False,
        history_only=True,
        **geography,
        config=dict(
            league=name,
            api_name=league["name"],
            api_country=country,
            api_type=league["type"],
            seasons_available=[],
            catalogue_seasons=sorted({s["year"] for s in item["seasons"]}),
        ),
        access_status="unverified",
    )
    national = "identity_national" in geography
    category = dict(
        league=name,
        category="national/men/senior/standard" if national else "club/men/senior/first",
        status="proposed",
    )
    return route, category


def generate(raw, registry, categories):
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("T279 目录原件指纹不符")
    index = {
        str(row["league"]["id"]): (i, row) for i, row in enumerate(json.loads(raw)["response"])
    }
    wanted = [(code, name, {"identity_national": True}) for code, name in NATIONS.items()]
    for federation, clubs in CLUBS.items():
        geography = {"identity_confederation": federation} if federation else {}
        wanted.extend((code, name, geography) for code, name in clubs.items())
    routes = registry["providers"]["apif"]
    taken = {row["config"]["league"]: code for code, row in routes.items()}
    for code, name, geography in sorted(wanted, key=lambda row: int(row[0])):
        i, item = index[code]
        route, category = _entries(item, code, name, **geography)
        proof = dict(path=CATALOGUE, sha256=SHA256, pointer=f"/response/{i}")
        route["evidence"] = [
            dict(
                kind="apif_raw_catalogue",
                **proof,
                claim="目录核对赛事、国家、类型与赛季。访问权限另核。",
            )
        ]
        category["evidence"] = [dict(**proof, claim="T279 国际赛事，成年男子类别待批。")]
        if (
            taken.setdefault(name, code) != code
            or routes.setdefault(code, route) != route
            or categories.setdefault(code, category) != category
        ):
            raise ValueError(f"{code} 已有其他登记或审批，不能覆盖")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--registry", type=Path, default=REGISTRY_PATH)
    parser.add_argument("--categories", type=Path, default=PATH)
    options = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    registry = load_registry(options.registry)
    categories = json.loads(options.categories.read_bytes())
    senior = json.loads(SCOPE_PATH.read_bytes())["other_senior_competitions"]
    if NATIONS.items() - senior.items():
        raise ValueError("先把 20 个国家队赛事写进成年男子国家队赛事清单")
    generate(options.archive.read_bytes(), registry, categories["competitions"])
    for path, value in ((options.registry, registry), (options.categories, categories)):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    load_categories(load_registry(options.registry), options.categories)
    codes = sorted((*NATIONS, *(code for clubs in CLUBS.values() for code in clubs)), key=int)
    count = sum(
        2023 <= year <= 2027
        for code in codes
        for year in registry["providers"]["apif"][code]["config"]["catalogue_seasons"]
    )
    LOG.info("%d 个赛事、%d 季，leagues=%s", len(codes), count, ",".join(codes))


if __name__ == "__main__":
    main()
