# T118 数据分支的换行规则补上 `acceptance/**`：采集机每班自检不再误报

来源：2026-12-02 Claude 验收 T108（#296）时发现，已写在那条回执里。所有者的既定要求是没出问题不要报成问题。

## 现状（main `e9671c5`，数据分支 `a0e0f693`）

- **采集机（Windows）每一班的原件自检都报同一个文件「对不上」。** T108 的自检（`src/zucai/archive_originals.py`）逐个核对归档文件的哈希。
  采集机检出数据分支时，`acceptance/2026-11-02-t12-robots/root.html` 被 Git 按文本文件换了行尾，字节变了，哈希就对不上；
  同一个文件在 Linux 的班次里核对通过，数据分支上的内容没有问题。
- **原因是数据分支的 `.gitattributes` 没有管到 `acceptance/`。** 这份规则由 `scripts/publish-football-feeds.sh`（第 50–78 行）在发布时逐条补齐，
  现在覆盖 `state/**`、`matches/*.csv`、`feed_manifest.json`、`models/**`、`forecasts/**`、`forecast_manifest.json`、`scoreboard/**`、`daily/**`、`sfc/**`、`web_research/**`，
  没有 `acceptance/**`（数据分支上这个目录有 31 个文件），也没有 `experiments/**`。
- **后果。** 真正的原件损坏和这条误报混在一起，每班都要人工分辨。

## 范围

1. 发布脚本在维护数据分支 `.gitattributes` 时补上 `acceptance/** -text`；写法、幂等判断与现有几条规则一致。
2. 核对自检还会校验哪些目录：凡是自检会核对哈希、现在又没有规则的目录（至少看 `experiments/**`），一并补上；不在自检范围内的不动。在 PR 描述里列出核对结果。
3. 规则生效后已检出的工作区不会自己变：在文档里写明采集机上要做的一次性动作（如果需要），或者让自检在核对前按规则重新检出受影响的文件；二选一，写明理由。
4. `docs/ARCHITECTURE.md` 同步。

## 不做

- 不改自检的判断标准，不把任何文件加进「忽略清单」。
- 不改数据分支上已有文件的内容，不重写历史。
- 不改已有几条规则。
- 开发环境不发真实请求；测试只用离线样本。

## 验收标准

1. 离线测试：发布脚本在没有这条规则的归档上运行一次 → `.gitattributes` 多出 `acceptance/** -text`；再运行一次 → 文件不变。
2. 离线测试：已有规则一条不少、顺序不变；带固定基线的候选发布（`PUBLISH_EXPECTED_BASE`）仍然不改 `.gitattributes`。
3. 写给 Claude：合并后采集机的第一班正式运行里，原件自检不再报 `acceptance/2026-11-02-t12-robots/root.html`；Linux 班次的自检结果与之前相同。回执里附运行链接。
4. 任何一条对不上 → 不发回执，Claude 在聊天窗口告诉所有者差在哪里。
