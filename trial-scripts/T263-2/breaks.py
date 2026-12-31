"""故意改坏 T263-2 的参考改法，一处一处看测试抓不抓得到。breaks.py <源码目录> <跑测试的脚本 rt.sh> <临时日志> [只跑哪几处]"""
import subprocess as S,sys
from pathlib import Path
W,rt,log=Path(sys.argv[1]),sys.argv[2],sys.argv[3]; only=set(sys.argv[4:])
G='src/zucai/predict/goal_pricing/'; T=G+'t263_transfers.py'; L=G+'t164_expected_lineup.py'; M=G+'t164_model.py'; P=G+'t164_players.py'; C=G+'t164_context.py'
J='src/zucai/job_technical.py'
FAST=['tests/test_t263_transfers.py']; MORE=['tests/test_t263_transfers.py','tests/test_t1646_audit_copy_consumers.py','tests/test_t149_formal_execution.py','tests/test_t263_absent_minutes.py','tests/test_t263_on_pitch.py']
B=[
 ('可疑日期也用',T,'if not doubtful and origin != target','if origin != target'),
 ('两头同一支队也用',T,'if not doubtful and origin != target','if not doubtful'),
 ('半年改成一年',T,'RECENT_DAYS = 180','RECENT_DAYS = 365'),
 ('半年的边界差一天',T,'<= RECENT_DAYS * _DAY','< RECENT_DAYS * _DAY'),
 ('三场改两场',T,'USUAL_MATCHES = 3','USUAL_MATCHES = 2'),
 ('加时也算',T,'total[player] += min(minutes, 90)','total[player] += minutes'),
 ('没有球员页的不算首发',T,'(game.minutes or dict.fromkeys(game.starters, 90))','(game.minutes or {})'),
 ('截点那一刻的也算知道',T,'if row[4] < at)','if row[4] <= at)'),
 ('不看什么时候知道',T,'rows = (row for row in self._moves[begin:end].tolist() if row[4] < at)','rows = (row for row in self._moves[begin:end].tolist())'),
 ('路过的也算离开',T,'left, joined = origins - targets - {0}, targets - origins - {0}','left, joined = origins - {0}, targets - origins - {0}'),
 ('路过的也算到了',T,'left, joined = origins - targets - {0}, targets - origins - {0}','left, joined = origins - targets - {0}, targets - {0}'),
 ('两个去处也算到了',T,'elif joined == {club}:','elif club in joined:'),
 ('两个来处随便挑',T,'min(left) if len(left) == 1 else None','min(left) if left else None'),
 ('离开以后又回来也算走',T,'and not last[1]\n',''),
 ('上场以前走过的也算走',T,'            and last[0] >= seen[player]\n',''),
 ('当天走的不算',T,'and last[0] >= seen[player]','and last[0] > seen[player]'),
 ('只看首发不看替补',T,'for player in (*game.starters, *game.bench, *game.minutes):','for player in (*game.starters,):'),
 ('老东家不合两支',T,'games = [game for team in self._teams.get(club, ()) for game in recent(team, when)]','games = [game for team in self._teams.get(club, ())[:1] for game in recent(team, when)]'),
 ('老东家不排次序',T,'            games.sort(key=lambda game: game.kickoff, reverse=True)\n',''),
 ('老东家不只看十场',T,'_shares(_recent(games[:10], when.value))','_shares(_recent(games, when.value))'),
 ('老东家不设半年',T,'_shares(_recent(games[:10], when.value))','_shares(games[:10])'),
 ('本队不设半年',T,'        games = _recent(games, at)\n        here = _shares(games)','        here = _shares(games)'),
 ('名单里没有的当成没人走',T,'if here is None or self._listed.get(club, _NEVER) >= at:','if here is None:'),
 ('不减新东家已踢的',T,'max(0.0, there.get(player, 0.0) - here.get(player, 0.0))','there.get(player, 0.0)'),
 ('新人在缺阵名单上也算来',T,'fsum(value for player, value in gained.items() if player not in absent)','fsum(gained.values())'),
 ('不带缺阵的那份也扣掉',T,'            fsum(gained.values()),\n        )','            fsum(value for player, value in gained.items() if player not in absent),\n        )'),
 ('以前来的也算新人',T,'if last is None or not last[1] or last[0] < since:','if last is None or not last[1]:'),
 ('来了又走的也算新人',T,'if last is None or not last[1] or last[0] < since:','if last is None or last[0] < since:'),
 ('删以后的多删一条',T,'moves = self._moves[self._moves[:, 4] < utc(cutoff).value]','moves = self._moves[self._moves[:, 4] < utc(cutoff).value - _DAY]'),
 ('删以后的没删',T,'moves = self._moves[self._moves[:, 4] < utc(cutoff).value]','moves = self._moves'),
 ('接口编号不分来源',T,"WHERE provider='apif' AND role='team'","WHERE role='team'"),
 ('接口编号不看哪一行',T,"WHERE provider='apif' AND role='team'","WHERE provider='apif'"),
 ('猜的时候不拿掉走了的',L,'            gone=self._gone(team, min(at, kickoff), games),\n',''),
 ('教的时候不拿掉走了的',L,'absent = self._gone(team, kickoff, games).union(missing)','absent = missing'),
 ('走了的还算伤愈',L,'returning=sorted(games[0].missing.difference(missing or (), gone)),','returning=sorted(games[0].missing.difference(missing or ())),'),
 ('走了的还算缺的人',L,'absent = None if missing is None else set(missing) - gone','absent = missing'),
 ('开球以后知道的也用',L,'when = min(at, target["kickoff_utc"])','when = at'),
 ('回执不写哪份名单',L,'            receipt["transfers"] = self.transfers.receipt\n','            pass\n'),
 ('不写谁走谁来',L,'                    slot["transfers"] = who\n','                    pass\n'),
 ('本队走的方向反了',M,'("own", "left_minutes", -1),','("own", "left_minutes", 1),'),
 ('对手走的方向反了',M,'("other", "left_minutes", 1),','("other", "left_minutes", -1),'),
 ('本队来的方向反了',M,'("own", "joined_minutes", 1),','("own", "joined_minutes", -1),'),
 ('对手来的方向反了',M,'("other", "joined_minutes", -1),','("other", "joined_minutes", 1),'),
 ('不带缺阵的读错数',M,'    "joined_minutes": "nominal_joined_minutes",\n',''),
 ('训练缓存不分带不带',M,'key += ("extras", "roster" in trial.extras, moved, marked)','key += ("extras", "roster" in trial.extras, marked)'),
 ('目标缓存不分带不带',M,'            "transfers" in trial.extras,\n            "absent_minutes" in trial.extras,','            "absent_minutes" in trial.extras,'),
 ('首发缓存不分带不带',C,'key += (roster, transfers)','key += (roster,)'),
 ('不带的版本也开名单',C,'            if transfers:\n                added["transfers"]','            if extras:\n                added["transfers"]'),
 ('截点查偷看没删名单',P,'transfers=lambda: self.transfers.truncated(at),','transfers=lambda: self.transfers,'),
 ('报告不写有没有数',G+'t182_selection_audit.py','"transfers": any(values.get("left_minutes") is not None for values in extras),','"transfers": True,'),
 ('还原底账不带名单',G+'t245_restore.py','            *t263_transfers.list_files(root),\n',''),
 ('大考取不下来也接着走',G+'t245_restore.py','    if (root / t263_transfers.MANIFEST).exists():\n        t263_transfers.stage(root, release=release)\n',''),
 ('命令行不带清单',G+'technical.py','        if people.exists():','        if False:'),
 ('出预测不带清单','src/zucai/cloud_predict.py','                TRANSFERS_MANIFEST,\n',''),
 ('原因写成计算失败','src/zucai/cloud_predict.py','                    "goal_pricing_transfers_missing",\n',''),
 ('正式模型缺名单往外冒',G+'formal.py','    except TransfersMissing as exc:','    except ZeroDivisionError as exc:'),
 ('日报不写原因','src/zucai/digest_views.py','        "goal_pricing_transfers_missing": "转会名单没有还原",\n',''),
 ('日报算力度漏了来的','src/zucai/digest_absences.py','            "own_joined_minutes",\n            "other_joined_minutes",\n',''),
 ('体检没有名单就停',G+'health_inputs.py','    except TransfersMissing as exc:\n        return dict(reason=str(exc))','    except ZeroDivisionError as exc:\n        return dict(reason=str(exc))'),
 ('体检走来写反',G+'health_inputs.py','(values["left_minutes"], values["joined_minutes"])','(values["joined_minutes"], values["left_minutes"])'),
 ('每天取不下来就停',G+'technical.py','        t263_transfers.stage(root, release=release)\n    except Exception as exc:','        t263_transfers.stage(root, release=release)\n    except ZeroDivisionError as exc:'),
 ('每天不取名单',G+'technical.py','        t263_transfers.stage(root, release=release)\n','        pass\n'),
 ('命令行还原不取名单',G+'technical.py','    if transfers:\n        stage_transfers(destination.parent, release)\n',''),
 ('和技术库同一个进程取',J,'        transfers=False,\n',''),
 ('名单不限时',J,'            timeout=TRANSFER_SECONDS,\n','            timeout=20 * 60,\n'),
 ('卡住时往外冒',J,'    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:','    except OSError as exc:'),
 ('不另开进程取',J,'        _fetch_transfers(root)\n','        pass\n'),
 ('另开的进程什么都不做',J,'        technical.stage_transfers(root, _release(cache))\n',''),
 ('另开的进程走错路',J,'    if sys.argv[1] == "transfers":','    if False:'),
 ('没有清单也去取',J,' and (root / t263_transfers.MANIFEST).exists()',''),
 ('试算用带钥匙的下载',J,'    return _PublicAttachments() if trial else ReleaseStore()','    return ReleaseStore()'),
]
missed=[]; B=[b for b in B if not only or b[0] in only]
for name,f,o,n in B:
    p=W/f; t=p.read_text(encoding='utf-8')
    if t.count(o)!=1: print('对不上',name,t.count(o),flush=True); missed.append(name+'（对不上）'); continue
    p.write_text(t.replace(o,n),encoding='utf-8'); ok=False
    try:
        for tests in (FAST,MORE,[*MORE,'tests/test_t245_full_replay.py','tests/test_t164_daily.py','tests/test_t245_restore.py','tests/test_t188_daily.py']):
            tests=[x for x in tests if (W/x).exists()]
            S.run(['bash',rt,str(W),log,*tests],check=False); out=open(log,encoding='utf-8').read(); ok=out.splitlines()[-1]!='rc=0'
            if ok: break
    finally: p.write_text(t,encoding='utf-8')
    first=[l for l in out.splitlines() if l.startswith(('FAILED','ERROR'))]
    print(('抓到' if ok else '没抓到'),name,len(first),first[0].split('::')[-1][:80] if first else out.splitlines()[-1],flush=True)
    if not ok: missed.append(name)
print('一共',len(B),'处，没抓到',missed)
