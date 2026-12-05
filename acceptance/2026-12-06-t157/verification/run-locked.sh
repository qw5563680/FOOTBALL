#!/usr/bin/env bash
set -euo pipefail
umask 077
cd /dev/shm/t157-source
run_dir=/workspace/work/t157-rerun
prefix=${1:?supply an attempt label}
workers=${2:-3}
export TMPDIR=/dev/shm
export PYTHONPATH="$run_dir/offline:$PWD/src"
export GIT_NO_LAZY_FETCH=1 PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
unset API_FOOTBALL_KEY FOOTBALL_DATA_ORG_TOKEN GITHUB_ACTIONS GITHUB_SHA
printf 'started_utc=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$run_dir/$prefix.started"
TIMEFORMAT=$'wall_seconds=%R\nuser_seconds=%U\nsystem_seconds=%S'
{ time /workspace/work/t48-venv/bin/python -u "$run_dir/locked_parallel.py" \
    --db /dev/shm/t157-input/candidate/feeds.db \
    --out /dev/shm/t157-result \
    --checkpoint "$run_dir/checkpoint" \
    --workers "$workers" \
    --as-of 2026-12-01T00:00:00+08:00 2>&1; } 2> "$run_dir/$prefix.time"
printf 'finished_utc=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$run_dir/$prefix.finished"
