#!/usr/bin/env bash
# Run only after the production data and its publication evidence are pushed.
set -euo pipefail

archive=$(cd "$1" && pwd -P)
compute_budget=$3
publisher="$(cd "$(dirname "$0")" && pwd -P)/publish-football-feeds.sh"
run_id="$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
official=$(git -C "$archive" rev-parse HEAD)
ref=refs/remotes/origin/data/football-feeds
refspec="refs/heads/data/football-feeds:$ref"
scratch=
attachment_pushed=false
result="实验未生成（experiment_failed）"
started=$(date -u +%s)
deadline=$((SECONDS + 36 * 60))
if [[ -n "${PREDICT_OPTIONAL_DEADLINE:-}" ]]; then
  job_deadline=$((SECONDS + PREDICT_OPTIONAL_DEADLINE - started))
  if (( job_deadline < deadline )); then deadline=$job_deadline; fi
fi

within_budget() {
  local limit=$1 remaining=$((deadline - SECONDS))
  shift
  (( remaining > 0 )) || return 124
  if (( remaining > limit )); then remaining=$limit; fi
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
      python -m zucai.cloud_predict experiments --archive "$scratch" --run-id "$run_id" \
      --production-state "$state"
}

run_existing_stage() (
  trap finish EXIT
  if new_worktree "$official" t88-experiments && run_experiments; then
    if publish_with_receipts "$official"; then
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
      124|137) reason=experiment_timeout ;;
      130|143) reason=experiment_cancelled ;;
      *) reason=experiment_failed ;;
    esac
  fi
  result="实验未生成（$reason）"
  if ! remove_worktree || ! refresh_data_ref "$archive" ||
     [[ $(git -C "$archive" rev-parse "$ref") != "$official" ]]; then
    # An ambiguous push or concurrent update may already have published evidence.
    result+="；远端未确认仍在正式基线，保留远端现有归档。"
    return 0
  fi
  if new_worktree "$official" t88-experiments && within_budget 180 \
    python -m zucai.cloud_predict experiment-unavailable --archive "$scratch" --run-id "$run_id" \
    --production-state "$state" --reason "$reason" && publish_with_receipts "$official"; then
    result+="；缺席原因及发布回执已确认。"
  else
    result+="；缺席原因未确认发布。"
  fi
)

printf '\n实验阶段开始：%s（北京时间 %s）。计算预算上限 %s 秒。\n' \
  "$(date -u -d "@$started" +%FT%TZ)" \
  "$(TZ=Asia/Shanghai date -d "@$started" '+%F %T')" "$compute_budget" >> "$GITHUB_STEP_SUMMARY"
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
run_existing_stage || printf '实验阶段异常退出。\n' >&2

# Give goal pricing its own clock and worktree after the existing experiments finish.
started=$(date -u +%s)
deadline=$((SECONDS + 21 * 60))
if [[ -n "${PREDICT_OPTIONAL_DEADLINE:-}" ]] && (( job_deadline < deadline )); then
  deadline=$job_deadline
fi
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
  # Both technical-row restoration and inference share this 15-minute compute budget.
  local budget=$((deadline - SECONDS - 300))
  if (( budget > 895 )); then budget=895; fi
  (( budget > 0 )) || return 124
  ZUCAI_GITHUB_DEADLINE="$(($(date -u +%s) + budget))" \
    PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
    within_budget "$budget" python -m zucai.cloud_predict goal-pricing --archive "$scratch" \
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
    124|137) reason=timeout ;;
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
  python -m zucai.cloud_predict goal-pricing --archive "$scratch" --run-id "$run_id" \
  --production-state "$state" --code-sha "$code_sha" --reason "$reason" &&
  publish_with_receipts "$goal_base" --goal-pricing-run "$run_id"; then
  result+="；缺席原因及发布回执已确认。"
else
  result+="；缺席原因未确认发布。"
fi
