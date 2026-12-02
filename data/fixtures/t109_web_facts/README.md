# T109 联网赛前事实离线样本

五份研究响应来自 `data/football-feeds` 的固定提交 `a95c8618c3ba793573aba603c49348529abe624e`，均为 T70 手动运行。正文沿用当时的 Markdown 报告格式，样本用来重放接口的引用区间、来源列表和日期字段。T109 的固定行格式另用离线测试数据覆盖。

| 运行号 | 样本 | 原件 SHA-256 | 样本 SHA-256 | 原件 |
| --- | --- | --- | --- | --- |
| `46122498875-1` | `46122498875-1.research.json` | `bb208293818d38468d13b888d5b3bbbdd649d61598fe3ac1b595b5875314adc1` | `3e27d5bb3f52bb1a66eef4e1a59dad3043775bbf1b5701e63638d718cd11bbb2` | [1.response.json](https://github.com/qw5563680/FOOTBALL/blob/a95c8618c3ba793573aba603c49348529abe624e/forecasts/2026-11-28/46104842680-1/web_research/46122498875-1/1.response.json) |
| `46125497755-1` | `46125497755-1.research.json` | `182172041ddaaaff6607687b3888528d843ef926e086762fa9389327ed99204a` | `d85d7e5c08f2fec5072eb865e6f382862e1f3e1af6470af6c5019e8bad40850f` | [1.response.json](https://github.com/qw5563680/FOOTBALL/blob/a95c8618c3ba793573aba603c49348529abe624e/forecasts/2026-11-28/46104842680-1/web_research/46125497755-1/1.response.json) |
| `46133000711-1` | `46133000711-1.research.json` | `1e865e19d55bad160b394510a3988eff113d8e6a365bbb062f142eea7fa7e156` | `49f4ea3792a71ec1d5d55c1efe98f432a438e53c3ab984976c7c241708b0d7a7` | [1.response.json](https://github.com/qw5563680/FOOTBALL/blob/a95c8618c3ba793573aba603c49348529abe624e/forecasts/2026-11-28/46127794284-1/web_research/46133000711-1/1.response.json) |
| `46141436280-1` | `46141436280-1.research.json` | `569f20e8a0e2eb1c3789ec50e29ca396730c8825410f1f2b129f9fc212887873` | `493e142fa099744e24f95e724c4c25fbfdb066219bb79724a8eb10308fd6b6df` | [1.response.json](https://github.com/qw5563680/FOOTBALL/blob/a95c8618c3ba793573aba603c49348529abe624e/forecasts/2026-11-28/46137121095-1/web_research/46141436280-1/1.response.json) |
| `46144898949-1` | `46144898949-1.research.json` | `0436f4be3de5f52a356b37c10c531a9eaec4b6f132e361b973a6a088d8cb53c0` | `a3f6c9e251fc11b0707211d028d5b19ff1a92b5b53d6a47ac9870f7989efb7b3` | [1.response.json](https://github.com/qw5563680/FOOTBALL/blob/a95c8618c3ba793573aba603c49348529abe624e/forecasts/2026-11-28/46137121095-1/web_research/46144898949-1/1.response.json) |

各样本从原件取 `research_response`。按表中顺序，正文分别保留原文前 756、658、883、752、448 个 Unicode 字符，均在完整行后结束。保留 `end_index` 落在边界以内的标注及对应网址的搜索来源，维持原顺序及各字段原值。删去搜索查询，其他研究响应元数据照录。样本使用 UTF-8、两空格缩进并保留末尾换行，每份 10–15 KB。

`46125497755-1` 的两条真实 FotMob 标注保留原始区间 `[414, 539)`，从主队首发行句末 `。` 开始，跨过换行，在客队伤停行内结束。该样本保留英文 FotMob 来源的 `published_at` 原值 `2026-11-27T16:00:00+00:00`（北京时间 11 月 28 日）及俄文 FotMob 来源的 `null`。五份完整原件的 61 个非空发布日期都采用北京时间零点对应的 UTC 时刻，另有 12 个空值。

| 状态与运行号 | 样本及取法 | 归档清单 SHA-256 | 样本 SHA-256 | 归档清单 |
| --- | --- | --- | --- | --- |
| HTTP 400，`46122498875-1` | `http-400.archived.json`。按 UTF-8 原样写入 `records[0].provider_error.detail`，归档的 `http_status` 为 400。 | `18d267c6df29ed561005d84fd02e35583ff857217524f5bbe207b9958a9b8a35` | `a1860edaed7d2823c55b6af4cbaa410207f8a8311ad70caf9475794270ec13b6` | [web_research.json](https://github.com/qw5563680/FOOTBALL/blob/a95c8618c3ba793573aba603c49348529abe624e/forecasts/2026-11-28/46104842680-1/web_research/46122498875-1/web_research.json) |
| HTTP 422，`46117321872-1` | `http-422.synthetic.json`（构造）。归档仅保存 `http_status` 422。样本按适配器的 `error.message` 形态写入简短示例。 | `0f3d9f264cd9626dc87b78434284b9853b860e69afa12aa636e5a722cd4961b8` | `90785b2cc954fa8ce49d667d34235a364a1d2f1f2d37e2f7387f9ad81720223a` | [web_research.json](https://github.com/qw5563680/FOOTBALL/blob/a95c8618c3ba793573aba603c49348529abe624e/forecasts/2026-11-28/46104842680-1/web_research/46117321872-1/web_research.json) |
