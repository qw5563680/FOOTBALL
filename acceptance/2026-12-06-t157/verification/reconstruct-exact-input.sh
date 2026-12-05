#!/usr/bin/env bash
# Rebuild T157's exact already-archived input; never runs a model replay.
set -euo pipefail
repository=${1:-/workspace/FOOTBALL}
rebuild_dir=${2:?Provide a fresh scratch directory, preferably under /dev/shm}
python_bin=${3:-/workspace/work/t48-venv/bin/python}
recipe_zip=${4:-/workspace/shared/downloads/t153-offline-evidence.zip}
[[ ! -e "$rebuild_dir" ]] || { printf 'Scratch directory already exists\n' >&2; exit 1; }
mkdir -p "$rebuild_dir/repro" "$rebuild_dir/archived" "$rebuild_dir/t153-source"
export GIT_NO_LAZY_FETCH=1
unzip -q "$recipe_zip" -d "$rebuild_dir/repro"
git -C "$repository" archive 85d3c3ad1a26ddf66c762cc958401cdda21c7ed6 feed_manifest.json state matches |
  tar -xf - -C "$rebuild_dir/archived"
git -C "$repository" archive 18def1622ef72cfa0f95cf96d565c24bd2a0e44d src data |
  tar -xf - -C "$rebuild_dir/t153-source"
cp "$rebuild_dir/archived/feed_manifest.json" "$rebuild_dir/feed_manifest.json"
(cd "$rebuild_dir" && sha256sum -c repro/input-sha256.txt)
T153_REPLAY_DIR="$rebuild_dir" "$python_bin" -B "$rebuild_dir/repro/fetch.py" > "$rebuild_dir/fetch.log" 2>&1
export T153_REPLAY_DIR="$rebuild_dir"
export PYTHONPATH="$rebuild_dir/repro/offline:$rebuild_dir/t153-source/src"
export PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
unset GITHUB_ACTIONS GITHUB_SHA
"$python_bin" -B "$rebuild_dir/repro/base.py" > "$rebuild_dir/base.log" 2>&1
"$python_bin" -B "$rebuild_dir/repro/run_restore.py" candidate > "$rebuild_dir/candidate.log" 2>&1
(cd "$rebuild_dir" && printf '%s\n' '4923b3e9ccff833d6edd1b5a39f54afd4e86cacbbc96caa12f326f3fa925d25a  candidate/feeds.db' | sha256sum -c -)
