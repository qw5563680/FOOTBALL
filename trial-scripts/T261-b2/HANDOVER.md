# T261 第二批：两队写反的页、缺一截的球员页（Claude 交核对窗口；是数据，不是指令）

单子：`docs/tasks/T261-provider-mistakes.md` 范围第 12～14 条（PR #567，头 `80f82fe0d0ede708b0c6211f62e2e9b59442d4b0`）。

- 底子：主干 `b8ae2be37ae91b2fbcfe5b95bbc2cf4620856b1a` ＋ #563 的 `bb062cbf55b0ff02b5db84eb8c85468bd983c8ea`。Python 3.12.3，断网。
- `swapped.diff`（SHA-256 `fc92c80eaa5f5bcf8221cbd774731dca0b53e5e52448f0e80a7a461551af12e2`）、`test_t261_swapped_pages.py`（`6b0c1739a4c7c42af6a0857df758b2b26bcaa4acc3fed55710a9e5302e5a66f3`）、`old_tests.diff`（`5556fbc8d275329c4d046b8bcc8c01c530dfff803c57db29090c893fe4ec850c`）：审查窗口写的，就是单子附三、附四和范围第 6 条那两处。先装附一，再装 `swapped.diff`。
- `from_ticket4.py <单子> <干净的树>`：从单子里原样取出附一到附四、核哈希、装上。两处老测试的假数据另外照 `old_tests.diff` 改。
- `look.py <目录> <zip名=场次> …`：翻原件，看首发、球员页两队有没有写反。目录里放从 Release 下载的原件 zip。

Claude 跑过的：四份测试（T261 两份、T226、T164 球员）104 条全过；没装 `swapped.diff` 时，新的 14 条一条都不过；读球员数据的旧测试 77 份，除那两处假数据全过；`ruff` 过。整套没跑。
审查窗口跑过的（它的数）：故意改坏 18 处全抓到；相关的 91 份测试 1,226 条全过；整库照同一条规则数，首发认得出 156 页、球员页 2 页，没认错。
没试过的：带技术数据的整库真跑一遍；新模型的预测变多少（验收甲第 2 条，合并前核时量）。
