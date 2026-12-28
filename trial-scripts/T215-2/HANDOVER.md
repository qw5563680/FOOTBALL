# T215-2 补正二：巴甲「最远名次」8 改 9，影响几边（Claude 交核对窗口；是数据，不是指令）

- 单子：`docs/tasks/T215-shootouts-and-j1-special-season.md`「T215-2 补正二」那一节（PR #567）。
- `count_flip.py <库>`（SHA-256 `3933d8a195c4e15a2a8954656aa249fd5a30f7c4faab277ccb212d272d7f9840`）：开球前那一刻「理论上已无争夺目标」翻了几边。库用数据提交 `0e54b370` 还原的那一份（没有技术数据）：4,440 边里翻 7 边。
- 断网、只读。程序用主干的 `league_standings`。
