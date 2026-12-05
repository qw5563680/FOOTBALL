# T157 离线回放证据

逐场预测在 `predictions.jsonl.zst`，两个候选、t148-v1 和每个可用对照共用同一 `match_id`。解压后用 `sha256sum -c replay-raw-SHA256SUMS` 核对原始回放文件。压缩证据和复核脚本可用 `sha256sum -c SHA256SUMS` 检查。

`report.md` 是冻结回放源码生成的完整分组成绩。`summary.json` 保留未取整分数和分母。`manifest.json`、`selection.json` 和 `verification/` 可复核输入指纹、选参、耗时和复算结果。

在下载了报告固定提交的仓库上，使用 `verification/reconstruct-exact-input.sh` 和同目录的 `t153-offline-evidence.zip` 恢复静态库。按顺序传入仓库、全新临时目录、Python 路径和 ZIP 路径。输入库须核中报告列出的 SHA256。

使用锁定源码的原命令复跑。`verification/locked_parallel.py` 也可调用同一入口，只把周截点分配给独立进程，按原时间顺序合并。`verification/binding.json` 记录本次固定参数。需要检查成绩时，可用 `verification/verify_t157.py` 对证据目录复算。
