"""把新程序逐处改坏，看新测试拦不拦得住；没拦住再跑相关老测试。用法：breaks.py <源码副本> <rt.sh> <日志>"""
import subprocess, sys
from pathlib import Path
W, RT, LOG = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
F = {"rep": "src/zucai/report/sfc.py", "drw": "src/zucai/sfc_draws.py", "lst": "src/zucai/predict/goal_pricing/manual_lists.py",
     "lnk": "src/zucai/fd_stats_links.py", "gate": "src/zucai/identity_gate_evidence.py", "mov": "src/zucai/kickoff_moves.py",
     "conf": "tests/conftest.py", "msfc": "src/zucai/scoreboard/monthly_sfc.py", "mren": "src/zucai/scoreboard/monthly_render.py", "cmd": "src/zucai/scoreboard/command.py", "shoot": "tests/test_t215_shootout_points.py"}
B = [
 ("rep", '    if batch.get("formal_model") in (None, GOAL_PRICING):\n        return label\n', "", "新模型那班也换了词"),
 ("rep", 'in (None, GOAL_PRICING)', "in (GOAL_PRICING,)", "老存档（没写正式模型）也换了词"),
 ("rep", 'definition.get("fitting_method") == POOL_FITTING_METHOD and ', "", "不看是不是杯赛池子"),
 ("rep", ' and definition.get("league") != POOL', "", "欧战那个池子也写实验"),
 ("rep", 'return label if cup_pool and label == "P2 实验" else', "return label if cup_pool else", "杯赛池子不管写的什么都照抄"),
 ("rep", "_row_reason(r, _model_label(r, batch))", '_row_reason(r, r.get("p2_label") or "P2 实验")', "整处退回老写法"),
 ("drw", '    if key not in ("14场销售额", "任九销售额"):\n        return False\n', "", "注数、奖金写 0 也算没给"),
 ("drw", '_number(field["check"]) == 0 and bool(_number(field["official"]))', '_number(field["check"]) == 0', "官方也写 0 照样算没给"),
 ("drw", '_number(field["check"]) == 0 and bool(_number(field["official"]))', 'bool(_number(field["official"]))', "两边都有数、对不上也算没给"),
 ("drw", "    except InvalidOperation:\n        return False\n\n\ndef _recheck", "    except ZeroDivisionError:\n        return False\n\n\ndef _recheck", "读不成数字就报错"),
 ("drw", "kind = blanks if _not_given(name, field) else differences", "kind = differences", "整处退回老写法"),
 ("lst", ">= 2\n", ">= 1\n", "头一回合就报"),
 ("lst", ">= 2\n", ">= 3\n", "多两场不报"),
 ("lst", "played[home, away] - played[away, home]", "played[home, away]", "不看反过来那几场"),
 ("lst", '"added_turned": (PROBLEM,', '"added_turned": (OK,', "写反了不算要处理"),
 ("lst", '    "added_turned": "加进表",\n', "", "表里那一格没有字"),
 ("lnk", '        raise _NameLost(entry["canonical"])\n', "        raise _NameLost(name)\n", "名字写成归一以后的"),
 ("lnk", "：关联 {link['provider_fixture_id']} 的", "：", "不写是哪条关联"),
 ("lnk", "「{exc.name}」", "", "不写是哪个名字"),
 ("gate", 'row["status"] == "scheduled" and not results', "not results", "取消的那一行也跟着算完赛"),
 ("gate", 'row["status"] == "scheduled" and not results[row["match_id"]]', 'row["status"] == "scheduled"', "未赛却有比分的也放过"),
 ("gate", 'if r["status"] == "finished" and results[r["match_id"]]', 'if r["status"] == "finished"', "完赛没比分也认"),
 ("gate", '            owners[i] = dict(row, status="finished")\n', '            owners[i]["status"] = "finished"\n', "改动了传进来的那份"),
 ("gate", '            results[row["match_id"]] = results[played["match_id"]]\n', "", "比分没跟过来"),
 ("gate", '    result = results[row["match_id"]]\n', '    result = state["results"].get(row["match_id"])\n', "最后交出去的还是没比分"),
 ("mov", '        raw_location=_archived_location(raw_location or ""),\n', '        raw_location=raw_location or "",\n', "谁都不去文件夹"),
 ("mov", "        raw_location=raw_location,\n        status_only=cancelled,", "        raw_location=_archived_location(raw_location),\n        status_only=cancelled,", "赛程那条路去两遍"),
 ("mov", 'if path.startswith(("release:", "http://", "https://")):', 'if path.startswith("release:"):', "网址被抹成空的"),
 ("conf", "    with mock.patch.dict(os.environ):\n        yield\n", "    yield\n", "环境变量不还原"),
 ("msfc", "except (OSError, ValueError, KeyError, TypeError, AttributeError):\n        LOG.exception(\"每月战绩的冻结", "except _Unreadable:\n        LOG.exception(\"每月战绩的冻结", "坏一份存档，整张月表不更新"),
 ("msfc", "TypeError, AttributeError):\n        LOG.exception(\"每月战绩的冻结", "TypeError):\n        LOG.exception(\"每月战绩的冻结", "存档写成别的样子还是整张不更新"),
 ("mren", "timedelta(days=1)\n        first", "timedelta(days=2)\n        first", "旧了两天才说"),
 ("mren", "> timedelta(days=1)\n        first", ">= timedelta(days=1)\n        first", "正好一天就说旧"),
 ("mren", "not (short or late)", "not short", "旧数还写到现在"),
 ("mren", "short=day != first, late=late)", "short=day != first)", "旧不旧没传下去"),
 ("mren", "        if late:\n            lines.append(", "        if False:\n            lines.append(", "不写数到哪一刻"),
 ("cmd", "    if as_of is None and replay_days is None:\n        monthly.update(archive, forecasts, at)\n", "    if as_of is None:\n        monthly.update(archive, forecasts, at)\n", "回看时也写月表"),
 ("shoot", "rows = [dict(row) for row in (*GAMES[:2], shootout(), GAMES[3], match(6, 1, 2))]", "rows = [*GAMES[:2], shootout(), GAMES[3], match(6, 1, 2)]", "样本又被改掉"),
]
FIRST = ["tests/test_t284_small_fixes.py", "tests/test_t273_monthly.py"]
T = "tests/test_fd_stats_links.py tests/test_sfc_report.py tests/test_t191_sfc_draws.py tests/test_t191_sfc_draws_collect.py tests/test_t210_kickoff_moves.py tests/test_t210_kickoff_writers.py tests/test_t213_hand_lists.py tests/test_t68_evidence_generation.py".split()
T = [t for t in T if (W / t).exists()]
for key, old, new, name in B:
    n = (W / F[key]).read_text(encoding="utf-8").count(old); assert n == 1, (name, n)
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
