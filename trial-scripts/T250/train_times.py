"""从「出预测」那个作业的日志里数旧模型后台每个联赛练了多少秒。只读日志，不联网、不跑项目程序。
用法：train_times.py <作业日志> [<作业日志> …]
每个联赛的用时＝它那行「训练成功」的时刻减前一个联赛的时刻；头一个联赛没有起点，写「—」。"""
import re, sys
from datetime import datetime
for path in sys.argv[1:]:
    before, rows, cap = None, [], None
    region = None
    for line in open(path, encoding="utf-8", errors="replace"):
        stamp = line[:26]
        if region is None and "Region:" in line:
            region = line.split("Region:", 1)[1].strip()
        m = re.search(r"Z (\S+) 训练成功：(\d+) 场", line)
        if m:
            now = datetime.fromisoformat(stamp)
            rows.append((m.group(1), int(m.group(2)), None if before is None else (now - before).total_seconds()))
            before = now
        elif "|旧模型后台|" in line:
            cap = (line.split("|旧模型后台|", 1)[1].strip(), None if before is None else (datetime.fromisoformat(stamp) - before).total_seconds())
    print("==", path.rsplit("/", 1)[-1], "机器", region, "练完", len(rows), "个")
    print("  ".join(f"{name} {'—' if sec is None else format(sec, '.0f')}秒/{n}场" for name, n, sec in rows))
    if cap:
        print("后台那一步：", cap[0], "| 最后一个练完到停：", None if cap[1] is None else round(cap[1]), "秒")
