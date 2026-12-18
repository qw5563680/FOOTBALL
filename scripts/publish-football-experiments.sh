#!/usr/bin/env bash
# Run only after the production data and its publication evidence are pushed.
set -euo pipefail

archive=$(cd "$1" && pwd -P)
compute_budget=$3
publisher="$(cd "$(dirname "$0")" && pwd -P)/publish-football-feeds.sh"
monitor=(python3 "$(dirname "$publisher")/../src/zucai/run_resources.py")
run_id="$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
official=$(git -C "$archive" rev-parse HEAD)
ref=refs/remotes/origin/data/football-feeds
refspec="refs/heads/data/football-feeds:$ref"
scratch=
attachment_pushed=false
result="实验未生成（experiment_failed）"
started=$(date -u +%s)
job_deadline=
if [[ -n "${PREDICT_OPTIONAL_DEADLINE:-}" ]]; then
  job_deadline=$((SECONDS + PREDICT_OPTIONAL_DEADLINE - started))
fi

start_stage() {
  started=$(date -u +%s)
  deadline=$((SECONDS + $1 * 60))
  if [[ -n "$job_deadline" ]] && (( job_deadline < deadline )); then deadline=$job_deadline; fi
}

start_stage 36

within_budget() {
  local limit=$1 remaining=$((deadline - SECONDS))
  shift
  (( remaining > 0 )) || return 124
  if (( remaining > limit )); then remaining=$limit; fi
  # The computation commands already carry a monitor. Cover the publication
  # scripts and their descendants in the same slot, without nesting the lock.
  if [[ "$1" == bash || "$1" == python ]]; then
    local label=后台发布
    if [[ "$1" == python ]]; then label="${3##*.}"; fi
    set -- "${monitor[@]}" --stage "$label" --seconds "$remaining" -- "$@"
  fi
  timeout --signal=TERM --kill-after=5s "${remaining}s" "$@"
}

remove_worktree() {
  if [[ -n "$scratch" ]]; then
    timeout --kill-after=5s 30s git -C "$archive" worktree remove --force "$scratch" ||
      rmdir "$scratch" || return
    scratch=
  fi
}

finish() {
  remove_worktree || printf '实验工作树清理失败。\n' >&2
  printf '\n实验阶段用时：%s 秒。%s\n' "$(($(date -u +%s) - started))" "$result" \
    >> "$GITHUB_STEP_SUMMARY"
}

refresh_data_ref() {
  within_budget 60 git -C "$1" fetch origin "$refspec"
}

new_worktree() {
  local base=$1 prefix=$2
  scratch=$(mktemp -d "$(dirname "$state")/$prefix.XXXXXX") || return
  within_budget 60 git -C "$archive" worktree add --detach "$scratch" "$base"
}

publish_with_receipts() {
  local base=$1 published
  shift
  (cd "$scratch" && PUBLISH_EXPECTED_BASE="$base" within_budget 120 bash "$publisher") || return
  attachment_pushed=true
  published=$(git -C "$scratch" rev-parse HEAD) || return
  refresh_data_ref "$scratch" || return
  [[ $(git -C "$scratch" rev-parse "$ref") == "$published" ]] || return
  within_budget 60 python -m zucai.forecast_publication --archive "$scratch" --published-ref "$ref" "$@" ||
    return
  (cd "$scratch" && PUBLISH_EXPECTED_BASE="$published" within_budget 120 bash "$publisher")
}

run_experiments() {
  local remaining=$((deadline - SECONDS - 30)) budget=$compute_budget
  # Leave room for the TERM-to-KILL grace period.
  if (( remaining < budget )); then budget=$remaining; fi
  (( budget > 0 )) || return 124
  # Reserve the duration of a Release request (120s) and a little cleanup time.
  ZUCAI_GITHUB_DEADLINE="$(($(date -u +%s) + budget - 125))" \
    timeout --signal=TERM --kill-after=30s "${budget}s" \
      "${monitor[@]}" --stage 并行实验 --seconds "$budget" -- python -m zucai.cloud_predict experiments --archive "$scratch" --run-id "$run_id" \
      --production-state "$state"
}

run_existing_stage() (
  base=$1
  trap finish EXIT
  printf '\n实验阶段开始：%s（北京时间 %s）。计算预算上限 %s 秒。\n' \
    "$(date -u -d "@$started" +%FT%TZ)" \
    "$(TZ=Asia/Shanghai date -d "@$started" '+%F %T')" "$compute_budget" >> "$GITHUB_STEP_SUMMARY"
  if new_worktree "$base" t88-experiments && run_experiments; then
    if publish_with_receipts "$base"; then
      result="实验阶段归档及发布回执已确认。"
      return 0
    fi
    if [[ "$attachment_pushed" == true ]]; then
      result="实验归档已推送，发布回执未确认（experiment_publication_failed）。"
      return 0
    fi
    reason=experiment_publication_failed
  else
    case $? in
      86) reason=experiment_memory ;;
      124) reason=experiment_timeout ;;
      130|143) reason=experiment_cancelled ;;
      *) reason=experiment_failed ;;
    esac
  fi
  result="实验未生成（$reason）"
  if ! remove_worktree || ! refresh_data_ref "$archive" ||
     [[ $(git -C "$archive" rev-parse "$ref") != "$base" ]]; then
    # An ambiguous push or concurrent update may already have published evidence.
    result+="；远端未确认仍在正式基线，保留远端现有归档。"
    return 0
  fi
  if new_worktree "$base" t88-experiments && within_budget 180 \
    "${monitor[@]}" --stage 实验缺席 --seconds 180 -- python -m zucai.cloud_predict experiment-unavailable --archive "$scratch" --run-id "$run_id" \
    --production-state "$state" --reason "$reason" && publish_with_receipts "$base"; then
    result+="；缺席原因及发布回执已确认。"
  else
    result+="；缺席原因未确认发布。"
  fi
)

run_dixon_coles() {
  # Reserve up to five minutes to discard a partial worktree and publish fallback evidence.
  local budget=$((deadline - SECONDS - 300))
  if (( budget > 1495 )); then budget=1495; fi
  (( budget > 0 )) || return 124
  within_budget "$budget" "${monitor[@]}" --stage 旧模型后台 --seconds "$budget" -- python -m zucai.cloud_predict dixon-coles --archive "$scratch" \
    --run-id "$run_id" --production-state "$state"
}

finish_dixon_coles() {
  remove_worktree || printf '旧模型后台工作树清理失败。\n' >&2
  printf '\n旧模型后台阶段用时：%s 秒。%s\n' "$(($(date -u +%s) - started))" "$result" \
    >> "$GITHUB_STEP_SUMMARY"
}

run_dixon_coles_stage() (
  local reason base=${1:-$official}
  start_stage 31
  trap finish_dixon_coles EXIT
  if new_worktree "$base" t149-dixon-coles && run_dixon_coles; then
    if publish_with_receipts "$base" --dixon-coles-run "$run_id"; then
      result="旧模型后台附件及发布回执已确认。"
      return 0
    fi
    if [[ "$attachment_pushed" == true ]]; then
      result="旧模型后台附件已推送，发布回执未确认（publication_failed）。"
      return 0
    fi
    reason=publication_failed
  else
    case $? in
      86) reason=memory ;; 124) reason=timeout ;;
      *) reason=failed ;;
    esac
  fi
  result="旧模型后台未生成（$reason）"
  if ! remove_worktree || ! refresh_data_ref "$archive" ||
     [[ $(git -C "$archive" rev-parse "$ref") != "$base" ]]; then
    result+="；远端基线已变化，保留远端现有归档。"
    return 0
  fi
  if new_worktree "$base" t149-dixon-coles && within_budget 60 \
    "${monitor[@]}" --stage 旧模型后台缺席 --seconds 60 -- python -m zucai.cloud_predict dixon-coles --archive "$scratch" --run-id "$run_id" \
    --production-state "$state" --reason "$reason" &&
    publish_with_receipts "$base" --dixon-coles-run "$run_id"; then
    result+="；缺席原因及发布回执已确认。"
  else
    result+="；缺席原因未确认发布。"
  fi
)

run_previous_goal_stage() (
  local base=$1 reason budget
  start_stage 31
  trap 'remove_worktree || true' EXIT
  budget=$((deadline - SECONDS - 300))
  if (( budget > 1495 )); then budget=1495; fi
  if (( budget <= 0 )); then
    reason=timeout
  elif new_worktree "$base" t164-previous-goal &&
    PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
      within_budget "$budget" "${monitor[@]}" --stage 补算上一任 --seconds "$budget" -- python -m zucai.cloud_predict previous-goal-pricing \
        --archive "$scratch" --run-id "$run_id" --production-state "$state" --code-sha "$GITHUB_SHA"; then
    if publish_with_receipts "$base" --previous-goal-run "$run_id"; then
      printf '\n上一任模型后台附件及发布回执已确认。\n' >> "$GITHUB_STEP_SUMMARY"
      return 0
    fi
    [[ "$attachment_pushed" == true ]] && return 0
    reason=publication_failed
  else
    case $? in 86) reason=memory ;; 124) reason=timeout ;; *) reason=failed ;; esac
  fi
  if remove_worktree && refresh_data_ref "$archive" &&
     [[ $(git -C "$archive" rev-parse "$ref") == "$base" ]] &&
     new_worktree "$base" t164-previous-goal && within_budget 60 \
       "${monitor[@]}" --stage 补算上一任缺席 --seconds 60 -- python -m zucai.cloud_predict previous-goal-pricing --archive "$scratch" \
       --run-id "$run_id" --production-state "$state" --code-sha "$GITHUB_SHA" --reason "$reason"; then
    publish_with_receipts "$base" --previous-goal-run "$run_id" || true
  fi
  printf '\n上一任模型后台未生成（%s），正式预测保留。\n' "$reason" >> "$GITHUB_STEP_SUMMARY"
)

if ! state=$(cd "$2" && pwd -P); then
  result+="；正式冻结输入不可读。"
  finish
  exit 0
fi
if ! refresh_data_ref "$archive" || [[ $(git -C "$archive" rev-parse "$ref") != "$official" ]]; then
  result="实验未启动；远端正式基线未确认。"
  finish
  exit 0
fi
if ! formal=$(within_budget 30 python -m zucai.formal_model --archive "$archive" --run-id "$run_id"); then
  result="实验未启动；无法确认本班正式模型。"
  finish
  exit 0
fi
experiment_base=$official
old_base=$official
if previous=$(within_budget 30 python -m zucai.formal_model --archive "$archive" --run-id "$run_id" --previous) &&
   [[ -n "$previous" ]]; then
  run_previous_goal_stage "$official" || printf '上一任模型后台阶段异常退出。\n' >&2
  start_stage 36
  if ! refresh_data_ref "$archive" || ! old_base=$(git -C "$archive" rev-parse "$ref") ||
     ! git -C "$archive" merge-base --is-ancestor "$official" "$old_base"; then
    result="实验未启动；未确认上一任模型后台阶段的远端基线。"
    finish
    exit 0
  fi
  experiment_base=$old_base
fi
if [[ "$formal" == goal-pricing ]]; then
  run_dixon_coles_stage "$old_base" || printf '旧模型后台阶段异常退出。\n' >&2
  start_stage 36
  if ! refresh_data_ref "$archive" ||
     ! experiment_base=$(git -C "$archive" rev-parse "$ref") ||
     ! git -C "$archive" merge-base --is-ancestor "$official" "$experiment_base"; then
    result="实验未启动；未确认旧模型后台阶段的远端基线。"
    finish
    exit 0
  fi
fi
run_existing_stage "$experiment_base" || printf '实验阶段异常退出。\n' >&2
if [[ "$formal" == goal-pricing ]]; then
  exit 0
fi

# Give goal pricing its own clock and worktree after the existing experiments finish.
start_stage 21
result="后台未生成（failed）"
finish_goal_pricing() {
  remove_worktree || printf '进球定价后台工作树清理失败。\n' >&2
  printf '\n进球定价后台阶段用时：%s 秒。%s\n' "$(($(date -u +%s) - started))" "$result" \
    >> "$GITHUB_STEP_SUMMARY"
}
trap finish_goal_pricing EXIT

if ! refresh_data_ref "$archive" ||
   ! goal_base=$(git -C "$archive" rev-parse "$ref") ||
   ! git -C "$archive" merge-base --is-ancestor "$official" "$goal_base"; then
  result+="；远端正式基线未确认。"
  exit 0
fi
code_sha=$(git -C "$(dirname "$publisher")/.." rev-parse --verify HEAD)

run_goal_pricing() {
  # Reserve time to discard an interrupted worktree and confirm two pinned pushes.
  # Inference reuses the same read-only snapshot as the other optional stages.
  local budget=$((deadline - SECONDS - 300))
  if (( budget > 895 )); then budget=895; fi
  (( budget > 0 )) || return 124
  ZUCAI_GITHUB_DEADLINE="$(($(date -u +%s) + budget))" \
    PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
    within_budget "$budget" "${monitor[@]}" --stage 新模型后台 --seconds "$budget" -- python -m zucai.cloud_predict goal-pricing --archive "$scratch" \
      --run-id "$run_id" --production-state "$state" --code-sha "$code_sha"
}

if new_worktree "$goal_base" t147-goal-pricing && run_goal_pricing; then
  if publish_with_receipts "$goal_base" --goal-pricing-run "$run_id"; then
    result="进球定价后台附件及发布回执已确认。"
    exit 0
  fi
  if [[ "$attachment_pushed" == true ]]; then
    result="进球定价后台附件已推送，发布回执未确认（publication_failed）。"
    exit 0
  fi
  reason=publication_failed
else
  case $? in
    86) reason=memory ;; 124) reason=timeout ;;
    *) reason=failed ;;
  esac
fi
result="后台未生成（$reason）"
if ! remove_worktree || ! refresh_data_ref "$archive" ||
   [[ $(git -C "$archive" rev-parse "$ref") != "$goal_base" ]]; then
  result+="；远端基线已变化，保留远端现有归档。"
  exit 0
fi
if new_worktree "$goal_base" t147-goal-pricing && within_budget 60 \
  "${monitor[@]}" --stage 新模型后台缺席 --seconds 60 -- python -m zucai.cloud_predict goal-pricing --archive "$scratch" --run-id "$run_id" \
  --production-state "$state" --code-sha "$code_sha" --reason "$reason" &&
  publish_with_receipts "$goal_base" --goal-pricing-run "$run_id"; then
  result+="；缺席原因及发布回执已确认。"
else
  result+="；缺席原因未确认发布。"
fi
