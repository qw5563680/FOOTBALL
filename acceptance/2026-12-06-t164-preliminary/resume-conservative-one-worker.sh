#!/bin/bash
set -euo pipefail
expected="${1:?supply the complete integrated code SHA}"
[[ "$expected" =~ ^[0-9a-f]{40}$ ]]
replay_name="${expected:0:8}"
replay_worktree="/dev/shm/t164-replay-conservative-$replay_name"
cd "$replay_worktree"
actual="$(git rev-parse HEAD)"
[[ "$actual" == "$expected" && -z "$(git status --porcelain)" ]]
[[ -s "/tmp/t164-replay/checkpoint-$replay_name/input.json" ]]
[[ -s "/workspace/work/t164-replay/frozen-selection-$replay_name/selection.json" ]]
if kill -0 111326 2>/dev/null; then
    printf 'Original replay is still active; do not start a second replay.\n' >&2
    exit 1
fi
export PYTHONPATH="/workspace/work/t157-rerun/offline:$replay_worktree/src"
export GIT_NO_LAZY_FETCH=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
printf 'UTC resume %s, code %s, task clock from 67c13051\n' "$(date -u +%FT%TZ)" "$actual"
sha256sum /workspace/work/t157-rerun/offline/sitecustomize.py
time /workspace/work/t58-fresh-venv/bin/python -m zucai.predict.goal_pricing.t164_replay \
  --db /dev/shm/t164-input/restored/feeds.db \
  --archive /tmp/t164-input/archive \
  --reconstruction /workspace/work/t164-inputs/reconstruction-provenance.json \
  --data-commit a5e8d8bdfb42581cba960bd9bf2fa9bf008533dd \
  --source-pr https://github.com/qw5563680/FOOTBALL/pull/370 \
  --t157-selection /workspace/work/t157-rerun/checkpoint/selection.json \
  --out /tmp/t164-replay/complete \
  --checkpoint "/tmp/t164-replay/checkpoint-$replay_name" \
  --workers 1
printf 'UTC end %s\n' "$(date -u +%FT%TZ)"
