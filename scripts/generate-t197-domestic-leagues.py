"""Reproduce the two T197-2 registration batches from the pinned, offline catalogue."""

import argparse
import hashlib
import json
import logging
from pathlib import Path

from zucai.identity_categories import PATH, load_categories
from zucai.league_registry import REGISTRY_PATH, load_registry

LOG = logging.getLogger(__name__)
CATALOGUE = "state/catalogue/51867779286-1/apif-raw.json"
SHA256 = "3394199a4a1b37f41a0031464ee1f18b82f7371f305f0ed395896af1dfe79b3f"
# T197 补正二，第八节。The two dispatches pair one league list with the other cup list.
LEAGUES_1 = (
    "42 63 72 100 106 110 128 136 141 144 164 172 179 197 203 207 210 218 239 242 250 "
    "252 261 262 265 268 270 271 274 278 281 283 286 288 296 299 301 305 308 315 318 "
    "323 332 342 344 345 355 357 367 368 369 373 380 387 389 393 417 419 542 571 636 "
    "758 765 1032 1087 1235"
).split()
CUPS_1 = (
    "108 112 130 147 167 168 174 181 185 199 206 209 212 220 241 267 273 285 298 302 "
    "314 321 347 359 375 420 491 498 499 500 501 508 509 527 544 545 546 551 555 560 "
    "639 654 656 677 680 709 713 716 721 723 727 732 738 802 810 816 818 821 824 825 "
    "830 837 838 842 852 853 857 863 896 898 917 930 959 961 964 1042 1049 1109 1113 "
    "1177 1178 1181 1199 1210 1212 1220 1221 1232 1249"
).split()
LEAGUES_2 = (
    "310 312 116 410 479 162 759 233 329 327 339 379 234 290 383 322 664 330 365 362 "
    "371 394 200 955 396 408 406 304 404 591 202 333 340"
).split()
CUPS_2 = (
    "259 335 341 384 385 486 495 503 511 517 530 539 559 612 655 657 658 659 661 665 "
    "672 674 707 708 714 719 720 726 729 756 757 761 809 812 822 831 839 864 884 895 "
    "905 944 958 1019 1050 1127 1167 1174 1176 1180 1187 1194 1197"
).split()
NAMES = {
    "42": "英乙",
    "144": "比甲",
    "179": "苏超",
    "128": "阿甲",
    "265": "智利甲",
    "262": "墨超",
    "147": "比利时杯",
    "181": "苏足总杯",
    "185": "苏联赛杯",
    "130": "阿根廷杯",
    "267": "智利杯",
}


def generate(raw, registry, categories):
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("T197-2 目录原件指纹不符")
    index = {
        str(row["league"]["id"]): (i, row) for i, row in enumerate(json.loads(raw)["response"])
    }
    routes = registry["providers"]["apif"]
    for code in LEAGUES_1 + CUPS_1 + LEAGUES_2 + CUPS_2:
        i, item = index[code]
        league, country = item["league"], item["country"]["name"]
        name = NAMES.get(code, f"{country} {league['name']}")
        proof = dict(path=CATALOGUE, sha256=SHA256, pointer=f"/response/{i}")
        route = dict(
            status="verified",
            mode="import",
            groups=["B"],
            relevant=True,
            daily=False,
            backfill=True,
            technical=False,
            history_only=True,
            config=dict(
                league=name,
                api_name=league["name"],
                api_country=country,
                api_type=league["type"],
                seasons_available=[],
                catalogue_seasons=sorted({s["year"] for s in item["seasons"]}),
            ),
            access_status="unverified",
            evidence=[
                dict(
                    kind="apif_raw_catalogue",
                    **proof,
                    claim="目录核对赛事、国家、类型与赛季。访问权限另核。",
                )
            ],
        )
        category = dict(
            league=name,
            category="club/men/senior/first",
            status="proposed",
            evidence=[dict(**proof, claim="T197 补正二第八节国内赛事，成年男子一线队类别待批。")],
        )
        if (
            routes.setdefault(code, route) != route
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
    generate(options.archive.read_bytes(), registry, categories["competitions"])
    for path, value in ((options.registry, registry), (options.categories, categories)):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    load_categories(load_registry(options.registry), options.categories)
    for n, codes in enumerate((LEAGUES_1 + CUPS_2, CUPS_1 + LEAGUES_2), 1):
        count = sum(
            2023 <= year <= 2027
            for code in codes
            for year in registry["providers"]["apif"][code]["config"]["catalogue_seasons"]
        )
        LOG.info("第 %d 班，%d 个赛事、%d 季，leagues=%s", n, len(codes), count, ",".join(codes))


if __name__ == "__main__":
    main()
