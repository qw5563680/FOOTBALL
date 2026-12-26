帮手 12-26 14:41–14:55 只读清查的结论（主干 653dea56 导出；是帮手的话，我抽查过的另记）——要点：
- 还原：cloud_feeds.py 724–776 建空库，照 state/teams.jsonl 带编号重插（761–765）；导出 438–452 按 id,name,aliases 排序。没有「用过的最大号」、没有 AUTOINCREMENT／sqlite_sequence、没有墓碑。
- 六处新建都让 SQLite 自己发号；带编号插入只有还原那一处。
- 删队两处：identity_canonical.py 1020；sources/apif_move.py 60（delete_if_unused；调用处 stats_identity.py 403、apif_reconcile.py 737、787、apif_scoped_reconcile.py 517）。
- 跨班读回、按球队编号记的：identity_redirects（会抛错，已知）；state/audit/apif_scoped_identity_merges.csv（team_for：编号现在是有名字的队＝不换号、行留着旧号、后面「技术数据 {table} 身份或主客校验失败」stats_archive.py 224；是另一个占位队＝「技术行与待并队的供应商编号或赛事不符」358）；state/audit/jc_canonical_identities.csv（旧编号只要在库就抛「Same-club receipt contradicts the current team inventory」669、714；每次 load_archive 都查）；state/audit/apif_provider_only_identities.csv（只查在不在库，被别的队领走也悄悄过）；state/alias_candidates/jc.json（170 行只比编号）；人员数据包按编号数引用（新队会「继承」旧引用，fd 并队被拒「存档人员数据仍引用原身份」）；别的都带名字或供应商编号核对，没事。
- stats_rows.py 285–286：换号是按光编号把上一版包里的行改号——只放宽 274–277 的话，新队自己的行会被改号，存的时候报「技术数据行 ID 冲突」（T240 的参考改法是把记录整条去掉，不进换号表，核对窗口整库试过能存）。
- state/teams.jsonl#/line/N 这种指针只有写的地方（identity_binding_archive.py 769、identity_official_ids.py 111–114、jc_catalogue_kickoffs.py 482–483），没有程序去读；删一支队，后面的行号都会变。
- predict/ 下面没找到按球队编号存盘的（旧模型参数按队名；goal_pricing 只是搜了一遍）。
- 没有测试钉着「新队拿下一个号」。球队表形状钉在：45 行按位置的 INSERT INTO teams VALUES（30 个测试文件）；列名 tests/test_t211_pregame_routes.py 33、tests/test_t119_apif_premerge.py 196、268；程序里 cloud_feeds.py 752–753、767–768，identity_binding_archive.py 299、310，jc_catalogue_kickoffs.py 378、416，apif_premerge_check.py 296。
- 没打开：forecast_archive.py、experimental_archive.py、pregame_watch.py、prematch/*、web_research.py；只搜没读：model_packages.py、frozen_models.py、sfc_state.py、stats_people_rows.py、predict/goal_pricing/*、identity_daily_gate.py、identity_gate_*.py。
