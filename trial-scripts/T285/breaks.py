"""把新程序逐处改坏，看新测试拦不拦得住；没拦住再跑相关老测试。用法：breaks.py <源码副本> <rt.sh> <日志>"""
import subprocess, sys
from pathlib import Path
W, RT, LOG = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
F = {"get": "src/zucai/scoreboard/monthly_review.py", "page": "src/zucai/scoreboard/monthly_review_render.py", "send": "src/zucai/monthly_review_notify.py",
     "cmd": "src/zucai/scoreboard/command.py", "dig": "src/zucai/digest_notify.py"}
B = [
 # 数怎么来
 ("get", 'sorted(scored, key=lambda row: instant(row["generated_utc"]))', "scored", "赔率按文件先后取，不按报出来的先后"),
 ("get", "        LOG.exception(\"每月复盘没读到赔率，这一班不更新，保留上一次的文件\")\n        return None", "        raise", "读赔率出错就停下记分板"),
 ("get", "if key[0] == side", "if key[1] == side", "上半场拿全场那个字母加"),
 ("get", "return max(OUTCOMES, key=halves.__getitem__)", 'return max("adh", key=halves.__getitem__)', "一样大的先后反了"),
 ("get", "max(BUCKETS[pool], key=p.__getitem__)", "min(BUCKETS[pool], key=p.__getitem__)", "赔率看好的取成最冷的"),
 ("get", 'result["five"] = stored.get("top_five_hit")', 'result["five"] = stored["model_hit"]', "前五比分拿成头一个"),
 ("get", "if grid is not None:", "if True:", "没有比分表的老存档报错"),
 ("get", "    if prices is None:\n        return\n", "    prices = prices or {}\n", "读不到赔率照样写，赔率全空"),
 ("get", "half=first == real[0]", "half=first == real[1]", "上半场对着全场结果判"),
 ("get", 'result["o_half"] = _first_half(prices["hafu"][1]) == real[0]', 'result["o_half"] = _first_half(prices["hafu"][1]) == real[1]', "赔率的上半场对着全场结果判"),
 ("get", "hf=stored[\"model_hit\"]", "hf=not stored[\"model_hit\"]", "半全场中没中反了"),
 ("get", 'home=row["home"] or "主队"', 'home=row["home"]', "没有队名就写空的"),
 ("get", "        LOG.exception(\"每月复盘没写成，保留上一次的文件\")", "        raise", "写页出错就停下记分板"),
 # 页面
 ("page", 'if r["fp"] and r["fp"] > 0.5]', 'if r["fp"] and r["fp"] >= 0.5]', "正好五成也算一边倒"),
 ("page", "return _share(part, whole) if whole >= FEW else", "return _share(part, whole) if whole > FEW else", "正好十场不写百分比"),
 ("page", "big = [item for item in leagues if len(item[1]) >= FEW]", "big = leagues", "不到十场的不折起来"),
 ("page", '    if len("\\n".join(out + every)) > LIMIT:', "    if False:", "太长了照样整张写"),
 ("page", "stamp if month == current else None", "stamp", "过完的月也写数到几点"),
 ("page", 'month: sorted(rows, key=lambda r: (r["kick"], r["home"]))', "month: rows", "按文件先后写，存档换个先后就变"),
 ("page", "        if rows\n    }\n    if not months", "    }\n    if not months", "一场没有的月也出一页"),
 ("page", "    if not months:\n        return {}\n", "", "一场都没有就报错"),
 ("page", "for month in sorted(months, reverse=True):", "for month in sorted(months):", "目录从老到新"),
 ("page", "    if at:\n        links.append(f\"上一个", "    if at > 1:\n        links.append(f\"上一个", "少写上一个月"),
 ("page", "    if at + 1 < len(order):", "    if at + 2 < len(order):", "少写下一个月"),
 ("page", "out = [marker(month), _around(months, month)", "out = [_around(months, month), marker(month)", "记号不在头一行"),
 ("page", "    if old.count(NOTE_START) != 1 or old.count(NOTE_END) != 1:\n        return None\n", "", "记号不成对也写"),
 ("page", "    if old.index(NOTE_END) < old.index(NOTE_START):\n        return None\n", "", "记号反了也写"),
 ("page", "NOTE_START + note + NOTE_END", "NOTE_START + NOTE_END", "手写的那一段盖掉"),
 ("page", 'key=lambda r: (-r["fp"], r["kick"], r["home"])', 'key=lambda r: (r["fp"], r["kick"], r["home"])', "最冷的排最后"),
 ("page", '    text = text.replace("](../", f"]({folder}/")\n', "", "去明细的链接打不开"),
 # 更新 GitHub
 ("send", 'if c["user"]["login"] in {"github-actions[bot]", api.owner}', "if True", "别人写的评论也认"),
 ("send", '{"github-actions[bot]", api.owner}', '{"github-actions[bot]"}', "所有者号写的评论不认"),
 ("send", "    if len(found) > 1:\n        raise ValueError(f\"有 {len(found)} 个都是「{name}」，分不清改哪一个\")\n", "", "两个一样的，随便改一个"),
 ("send", ' and "pull_request" not in i', "", "同名的 PR 也当那一页"),
 ("send", 'i["title"] == wanted', 'wanted in i["title"]', "标题沾边就算"),
 ("send", 'issue is None:\n        LOG.warning("没有「%s」那一页，每月复盘没放上去", TITLE)\n        return', 'issue is None:\n        issue = api.request("POST", f"{api.root}/issues", json={"title": TITLE})', "没有那一页就自己新开"),
 ("send", '        wanted = github_text(pages[name], _text(api.request("GET", paths[name])), urls, files)\n', "", "写以前不再取一遍，刚写的字没了"),
 ("send", "        if wanted is not None and wanted.rstrip() == _text(item).rstrip():\n            continue\n", "", "没变也写一遍"),
 ("send", '            LOG.warning("每月复盘 %s 里手写那一段的记号不对，这一块不改", name)\n            continue\n', "            wanted = pages[name]\n", "记号坏了就整块盖掉"),
 ("send", '(item.get("body") or "").replace("\\r\\n", "\\n")', '(item.get("body") or "")', "网页上存过一回就当变了"),
 ("send", "        if PAGE.fullmatch(path.stem)\n", "", "不相干的文件也往上放"),
 ("send", "    for page in (issue, _find(issues, OWNER_TITLE)):", "    for page in (issue,):", "进度那一页不置顶"),
 ("send", '        LOG.exception("每月复盘没放上去，日报不受影响")', "        raise", "更新不了就算日报失败"),
 ("send", "    except ValueError:\n        return \"\"\n", "    except KeyError:\n        return \"\"\n", "有两页同名，日报那页就开不出来"),
 ("send", '    urls["index"] = f"{site}/{here}#issue-{issue[\'id\']}"\n', '    urls["index"] = f"{site}/{here}"\n', "回目录的链接不往上跳"),
 # 接在哪
 ("cmd", "            monthly_review.quotes(database, scored)\n            if as_of is None and replay_days is None\n            else None\n", "            monthly_review.quotes(database, scored)\n", "回看时也读赔率"),
 # 第三版改的四处，各退回第二版
 ("page", '    if len(rows) >= FEW:\n        text += f"，命中率', '    if True:\n        text += f"，命中率', "头一句不到十场也写百分比"),
 ("page", "    if len(hot) >= FEW:\n", "    if hot:\n", "一边倒不到十场也写爆冷率"),
 ("page", "    if crowded:\n", "    if True:\n", "没有够五场的联赛也放一张空表"),
 ("page", "LIMIT = 60000", "LIMIT = 65000", "太长的那条线没给换网址留余地"),
 ("send", "if _text(c).startswith(marker(month))]", "if marker(month) in _text(c)]", "话里提到记号的评论也当成那个月"),
 ("cmd", "        monthly_review.update(archive, forecasts, at, review_quotes)\n", "", "记分板没接上"),
 ("dig", "        if history_root and report_day is None:\n            api.github", "        if history_root:\n            api.github", "补发老日报也去改那一页"),
 ("dig", "            api.github = GitHubApi(wait_for_quota=False)  # Extra pages never wait for quota.\n", "", "接口忙的时候干等，拖住日报那一步"),
 ("dig", "            monthly_review_notify.update(api, issues, Path(history_root).parent, repository)\n", "", "日报那一步没接上"),
 ("dig", "                        + monthly_review_notify.links(issues, repository),\n", "", "新的一个月没有那两行"),
]
FIRST = ["tests/test_t285_monthly_review.py"]
T = [t for t in "tests/test_t273_monthly.py tests/test_scoreboard_command.py tests/test_digest_notify.py tests/test_digest_history.py".split() if (W / t).exists()]
for key, old, new, name in B:
    n = (W / F[key]).read_text(encoding="utf-8").count(old); assert n == 1, (name, n)
print("准备好了", len(B), flush=True)
if len(sys.argv) > 4: sys.exit()
bad = 0
for key, old, new, name in B:
    p = W / F[key]; keep = p.read_text(encoding="utf-8")
    p.write_text(keep.replace(old, new), encoding="utf-8")
    try:
        subprocess.run(["bash", RT, str(W), LOG, *FIRST], timeout=300)
        if "rc=0" in Path(LOG).read_text(errors="replace").splitlines()[-1]: subprocess.run(["bash", RT, str(W), LOG, *T], timeout=600)
    except subprocess.TimeoutExpired: Path(LOG).write_text("卡住\nrc=timeout\n")
    finally: p.write_text(keep, encoding="utf-8")
    log = Path(LOG).read_text(errors="replace"); last = log.splitlines()[-1]; caught = "rc=0" not in last
    who = next((l.split("::")[-1].split(" ")[0][:90] for l in log.splitlines() if l.startswith("FAILED")), last)
    bad += not caught; print("拦住" if caught else "没拦住", name, "←", who, flush=True)
print("改坏", len(B), "漏", bad, flush=True)
