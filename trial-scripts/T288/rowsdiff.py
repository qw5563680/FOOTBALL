"""逐行看存着的技术数据：球队编号和比赛现在的主客一不一样（不一样、又是临时编号的，还原时才去核老并队记录）。
用法：rowsdiff.py <库> <技术数据清单.json> <分片文件夹>   （只读；分片的 SHA-256 逐个对）"""
import collections, hashlib, io, json, sqlite3, sys
from multiprocessing import Pool
import zstandard
DB, MANIFEST, SHARDS = sys.argv[1:4]
block = json.load(open(MANIFEST, encoding="utf-8")); block = block.get("technical_data", block)
def load():
    global SIDES, NAMES
    db = sqlite3.connect(f"file:{DB}?mode=ro&immutable=1", uri=True)
    SIDES = {m: (h, a) for m, h, a in db.execute("SELECT match_id,home_team_id,away_team_id FROM matches")}
    NAMES = dict(db.execute("SELECT id,name FROM teams"))
def one(shard):
    raw = open(f"{SHARDS}/{shard['name']}", "rb").read(); assert hashlib.sha256(raw).hexdigest() == shard["sha256"], shard["name"]
    count = collections.Counter()
    for line in io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(io.BytesIO(raw)), encoding="utf-8"):
        item = json.loads(line); row = dict(zip(block["columns"][item["table"]], item["row"]))
        if row.get("provider") != "apif": count["不是接口的行"] += 1
        elif row.get("team_id") is None or row.get("side") not in ("home", "away"): count["不带球队或主客"] += 1
        elif row["match_id"] not in SIDES: count["库里没有这场"] += 1
        elif row["team_id"] == SIDES[row["match_id"]][row["side"] == "away"]: count["一样"] += 1
        else:
            name = NAMES.get(row["team_id"])
            count["不一样：要去核老并队记录（临时编号或球队行没了）" if name is None or name.startswith("apif:team:") else "不一样：正式球队（走别的检查）"] += 1
    return count
if __name__ == "__main__":
    load()  # 库打不开就在这里停，不进进程池
    with Pool(4, load) as pool: total = sum(pool.imap_unordered(one, block["row_shards"]), collections.Counter())
    print("分片", len(block["row_shards"]), "；行", sum(total.values())); [print(" ", v, k) for k, v in total.most_common()]
