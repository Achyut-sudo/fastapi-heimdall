#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO="$(cd "$HERE/.." && pwd -P)"
INFRA="$HERE/infra"
RUNS="$INFRA/runs"
RESULTS="$HERE/results/cloud"
ZONE="us-central1-a"
POLL_SECONDS=60
BOOT_TIMEOUT_SECONDS=2700
GCLOUD_TIMEOUT=60
TRANSFER_TIMEOUT=1800
FORBIDDEN_OPTIONS=(--target --results --sync --cloud-config --dry-run --json)

usage() {
    cat <<'USAGE'
usage: bench.sh <command> [options] [selection options]

commands:
  plan    show what `up` would create, without creating anything
  list    show the runs that exist, and their state
  up      create the machines; the run starts by itself when they boot
  status  show the boot progress and the run's progress
  fetch   copy the results to results/cloud/<run id>/
  down    fetch the results, then delete everything the run created
  all     up, wait for the run to end, fetch, then down (down always runs)
  watch   wait for a run that is already running to end, fetch, then down (--run ID)
  report  build the performance report from results/cloud/ (needs no cloud):
          --format markdown|html|both, --from DIR, --out DIR, --allow-unclean

options:
  --source local|github   where the VMs get the code (default: local)
  --run ID                the run to act on (needed when several runs exist)
  --keep                  with all: do not run down at the end
  --yes                   with up and all: do not ask before creating

selection options (passed to the orchestrator): --scenarios, --groups, --storages,
  --workers, --concurrency, --runs, --duration, --profile, --verify-only
USAGE
}

say() { printf '%s\n' "bench.sh: $*"; }

with_timeout() {
    local seconds="$1"
    shift
    "$@" &
    local pid=$!
    ( sleep "$seconds" && kill "$pid" ) </dev/null >/dev/null 2>&1 &
    local watchdog=$!
    local code=0
    wait "$pid" || code=$?
    pkill -P "$watchdog" sleep >/dev/null 2>&1 || true
    kill "$watchdog" >/dev/null 2>&1 || true
    wait "$watchdog" 2>/dev/null || true
    return "$code"
}

gc() { with_timeout "$GCLOUD_TIMEOUT" gcloud "$@"; }
fail() { printf '%s\n' "bench.sh: error: $*" >&2; exit 1; }

COMMAND="${1:-}"
[ -n "$COMMAND" ] || { usage; exit 2; }
shift
SOURCE_KIND=local
RUN_ID=""
KEEP=0
YES=0
UP_STARTED=0
SELECTION=()
while [ $# -gt 0 ]; do
    case "$1" in
        --source) SOURCE_KIND="${2:-}"; shift 2 ;;
        --run) RUN_ID="${2:-}"; shift 2 ;;
        --keep) KEEP=1; shift ;;
        --yes) YES=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *)
            for forbidden in "${FORBIDDEN_OPTIONS[@]}"; do
                [ "$1" != "$forbidden" ] || fail "$1 is set by bench.sh itself"
            done
            SELECTION+=("$1"); shift ;;
    esac
done
case "$SOURCE_KIND" in local|github) ;; *) fail "--source must be local or github" ;; esac

if command -v tofu >/dev/null; then TOFU=tofu
elif command -v terraform >/dev/null; then TOFU=terraform
else fail "neither tofu nor terraform is installed"; fi
tf() { "$TOFU" -chdir="$INFRA" "$@"; }

run_dir() { printf '%s\n' "$RUNS/$RUN_ID"; }

use_run() {
    export TF_DATA_DIR="$(run_dir)/.terraform"
    export TF_PLUGIN_CACHE_DIR="$INFRA/.plugin-cache"
    mkdir -p "$(run_dir)" "$TF_PLUGIN_CACHE_DIR"
    if [ ! -f "$(run_dir)/.initialised" ]; then
        until mkdir "$INFRA/.init.lock" 2>/dev/null; do sleep 1; done
        tf init -input=false -reconfigure -backend-config="path=$(run_dir)/terraform.tfstate" >/dev/null || { rmdir "$INFRA/.init.lock"; fail "tofu init failed for run $RUN_ID"; }
        rmdir "$INFRA/.init.lock"
        touch "$(run_dir)/.initialised"
    fi
}

preflight() {
    for tool in gcloud uv git; do
        command -v "$tool" >/dev/null || fail "$tool is not installed"
    done
    PROJECT="${BENCH_PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
    [ -n "$PROJECT" ] || fail "no Google Cloud project: set BENCH_PROJECT or run gcloud config set project ID"
    gcloud auth application-default print-access-token >/dev/null 2>&1 || fail "no application-default login: run gcloud auth application-default login"
    say "project $PROJECT, zone $ZONE, using $TOFU"
}

selection_json() {
    (cd "$HERE" && uv run --quiet python -m orchestrator --dry-run --json ${SELECTION[@]+"${SELECTION[@]}"})
}

json_field() {
    uv run --quiet --no-project python -c "import json, sys; data = json.load(sys.stdin); print($1)"
}

runs() {
    [ -d "$RUNS" ] || return 0
    for dir in "$RUNS"/*/; do
        [ -f "$dir/vars.tfvars.json" ] && basename "$dir"
    done
    return 0
}

select_run() {
    if [ -z "$RUN_ID" ]; then
        local found
        found="$(runs)"
        [ -n "$found" ] || fail "no run exists"
        [ "$(printf '%s\n' "$found" | wc -l | tr -d ' ')" = 1 ] || fail "several runs exist, so pass --run ID: $(printf '%s ' $found)"
        RUN_ID="$found"
    fi
    [ -f "$(run_dir)/vars.tfvars.json" ] || fail "no run named $RUN_ID"
    use_run
}

bucket() { tf output -raw bucket; }

write_vars() {
    local selection="$1" storages commit dirty hours args
    storages="$(json_field '" ".join(data["storages"])' <<<"$selection")"
    hours="$(json_field 'min(48, int(data["seconds"] * 1.5 / 3600) + 2)' <<<"$selection")"
    commit="$(git -C "$REPO" rev-parse HEAD)"
    dirty=false
    [ -z "$(git -C "$REPO" status --porcelain -- benchmarks)" ] || dirty=true
    if [ "$SOURCE_KIND" = "github" ]; then
        git -C "$REPO" fetch --quiet origin
        [ -n "$(git -C "$REPO" branch -r --contains "$commit")" ] || fail "commit ${commit:0:12} is not on GitHub: push it, or use --source local"
        [ "$dirty" = false ] || say "warning: the uncommitted changes in benchmarks/ are NOT used with --source github"
        dirty=false
    fi
    args="${SELECTION[*]-}"
    mkdir -p "$(run_dir)"
    PROJECT="$PROJECT" RUN_ID="$RUN_ID" HOURS="$hours" SOURCE_KIND="$SOURCE_KIND" COMMIT="$commit" DIRTY="$dirty" ARGS="$args" STORAGES="$storages" \
        uv run --quiet --no-project python - > "$(run_dir)/vars.tfvars.json" <<'PY'
import json, os
storages = os.environ["STORAGES"].split()
print(json.dumps({
    "project": os.environ["PROJECT"],
    "run_id": os.environ["RUN_ID"],
    "max_run_hours": int(os.environ["HOURS"]),
    "source_kind": os.environ["SOURCE_KIND"],
    "source_commit": os.environ["COMMIT"],
    "source_dirty": os.environ["DIRTY"] == "true",
    "orchestrator_args": os.environ["ARGS"],
    "memorystore": "memorystore" in storages,
    "memorystore_tls": "memorystore-tls" in storages,
}, indent=2))
PY
    local seconds
    seconds="$(json_field 'data["seconds"]' <<<"$selection")"
    say "run $RUN_ID: $(json_field 'len(data["runs"])' <<<"$selection") runs, about $((seconds / 3600)) h $((seconds % 3600 / 60)) min, storages: $storages"
    say "every VM deletes itself after $hours h; code: $SOURCE_KIND, commit ${commit:0:12}$([ "$dirty" = true ] && echo ' (with uncommitted changes)')"
}

pack_code() {
    local archive="$INFRA/code.tar.gz"
    (cd "$REPO" && git ls-files -z --cached --others --exclude-standard -- benchmarks | tar --null -T - -czf "$archive")
    say "packed $(tar -tzf "$archive" | wc -l | tr -d ' ') files of benchmarks/ (git-ignored files are never included)" >&2
    printf '%s\n' "$archive"
}

cmd_plan() {
    preflight
    RUN_ID="plan$(date -u +%H%M%S)$$"
    RUN_ID="${RUN_ID:0:16}"
    local selection
    selection="$(selection_json)"
    use_run
    write_vars "$selection"
    tf plan -no-color -input=false -lock=false -var-file="$(run_dir)/vars.tfvars.json" | grep -E "^  # |^Plan:" || true
    rm -rf "$(run_dir)"
}

cmd_up() {
    preflight
    RUN_ID="r$(date -u +%y%m%d-%H%M%S)"
    local selection answer archive
    selection="$(selection_json)"
    [ "$(json_field 'len(data["runs"])' <<<"$selection")" != "0" ] || fail "the selection has no runs"
    [ ! -e "$(run_dir)" ] || fail "run $RUN_ID already exists; try again in a second"
    use_run
    UP_STARTED=1
    write_vars "$selection"
    if [ "$YES" = 0 ]; then
        read -r -p "bench.sh: create 3 VMs$(json_field '" and Memorystore" if any(s.startswith("memorystore") for s in data["storages"]) else ""' <<<"$selection") in $PROJECT now? This costs money (from your credit first). [y/N] " answer
        [ "$answer" = y ] || [ "$answer" = Y ] || { UP_STARTED=0; rm -rf "$(run_dir)"; fail "cancelled; nothing was created"; }
    fi
    say "creating the bucket"
    tf apply -input=false -auto-approve -var-file="$(run_dir)/vars.tfvars.json" -target=google_storage_bucket.bench >/dev/null \
        || fail "creating the bucket failed; run bench.sh down --run $RUN_ID to delete anything created"
    if [ "$SOURCE_KIND" = "local" ]; then
        archive="$(pack_code)"
        with_timeout "$TRANSFER_TIMEOUT" gcloud storage cp --quiet "$archive" "gs://$(bucket)/code.tar.gz" || fail "uploading the code failed; run bench.sh down --run $RUN_ID to delete anything created"
        rm -f "$archive"
    fi
    say "creating the network, the VMs and the rest (Memorystore takes a few minutes)"
    tf apply -input=false -auto-approve -var-file="$(run_dir)/vars.tfvars.json" >/dev/null \
        || fail "creating the machines failed; run bench.sh down --run $RUN_ID to delete anything created"
    say "created run $RUN_ID; the VMs are setting themselves up, then the run starts. Watch it with: bench.sh status"
}

read_status() {
    local found
    found="$(gc storage cat "gs://$(bucket)/results/status.json" 2>/dev/null)" || return 1
    printf '%s' "$found" | json_field 'data["state"]' >/dev/null 2>&1 || return 1
    printf '%s' "$found"
}

run_state() {
    local found
    if found="$(read_status)"; then
        printf '%s' "$found" | json_field 'data["state"]'
    else
        echo "unknown"
    fi
}

cmd_status() {
    select_run
    say "run $RUN_ID, bucket $(bucket)"
    for role in app redis load; do
        local line
        line="$(gc compute instances get-serial-port-output "hb-$RUN_ID-$role" --zone "$ZONE" 2>/dev/null | grep -o 'heimdall-bench [0-9T:Z-]* \[[a-z]*\] .*' | tail -1 || true)"
        printf '  %-6s %s\n' "$role" "${line:-(no boot output yet, or the VM is gone)}"
    done
    local memorystore
    memorystore="$(gc redis instances list --region "${ZONE%-*}" --filter="labels.heimdall-bench=$RUN_ID" --format="value(name)" 2>/dev/null | tr '\n' ' ' || true)"
    [ -z "$memorystore" ] || say "WARNING: Memorystore is running ($memorystore) and has no maximum lifetime: it is billed until bench.sh down deletes it"
    local status
    if status="$(read_status)"; then
        printf '%s' "$status" | json_field '"  state {state}: {completed} completed, {resumed} resumed, {failed} failed, {skipped} skipped, {checks_failed} with failed checks, of {total}; now {current}".format(**data)'
        gc storage cat "gs://$(bucket)/results/progress.log" 2>/dev/null | tail -8 | sed 's/^/  | /' || true
    else
        say "the run's status is not available right now (not written yet, or the read failed); the orchestrator's latest console lines:"
        gc compute instances get-serial-port-output "hb-$RUN_ID-load" --zone "$ZONE" 2>/dev/null \
            | grep -E '^[0-9]{2}:[0-9]{2}:[0-9]{2}  |Traceback|Error' | tail -8 | sed 's/^/  | /' || true
    fi
}

cmd_fetch() {
    select_run
    mkdir -p "$RESULTS/$RUN_ID"
    if ! gc storage ls "gs://$(bucket)/results/" >/dev/null 2>&1; then
        say "the run produced no results yet; nothing to fetch"
        return 0
    fi
    with_timeout "$TRANSFER_TIMEOUT" gcloud storage rsync --recursive --quiet "gs://$(bucket)/results" "$RESULTS/$RUN_ID" || fail "copying the results failed or took over $((TRANSFER_TIMEOUT / 60)) minutes"
    say "results in $RESULTS/$RUN_ID"
}

cmd_down() {
    select_run
    local vars
    vars="$(run_dir)/vars.tfvars.json"
    if (cmd_fetch); then
        say "deleting everything run $RUN_ID created"
        tf destroy -input=false -auto-approve -var-file="$vars" >/dev/null
        cp "$vars" "$RESULTS/$RUN_ID/vars.tfvars.json" 2>/dev/null || true
        rm -rf "$(run_dir)"
        say "deleted; nothing of run $RUN_ID is left in the project"
    else
        say "the results could not be fetched, so the bucket is KEPT; deleting the VMs and Memorystore only"
        tf destroy -input=false -auto-approve -var-file="$vars" -target=google_compute_instance.bench -target=google_redis_instance.plain -target=google_redis_instance.tls >/dev/null
        fail "run bench.sh fetch --run $RUN_ID, then bench.sh down --run $RUN_ID, to finish"
    fi
}

cmd_list() {
    local found
    found="$(runs)"
    [ -n "$found" ] || { say "no runs exist"; return 0; }
    for RUN_ID in $found; do
        use_run
        printf '  %-16s %s\n' "$RUN_ID" "$(run_state)"
    done
}

wait_for_end() {
    local state started=$SECONDS seen=0
    while :; do
        state="$(run_state)"
        case "$state" in
            finished|failed) say "the run is $state"; return 0 ;;
            unknown)
                if [ "$seen" = 0 ] && [ $((SECONDS - started)) -gt "$BOOT_TIMEOUT_SECONDS" ]; then
                    say "the run has not reported any state $((BOOT_TIMEOUT_SECONDS / 60)) minutes after the machines were created; giving up"
                    return 0
                fi ;;
            *) seen=1 ;;
        esac
        sleep "$POLL_SECONDS"
        cmd_status 2>/dev/null | tail -3 || true
    done
}

cmd_all() {
    if [ "$KEEP" = 0 ]; then
        trap 'if [ "$UP_STARTED" = 1 ]; then say "running down"; cmd_down; fi' EXIT
    fi
    cmd_up
    wait_for_end
}

cmd_watch() {
    [ -n "$RUN_ID" ] || fail "watch needs --run ID (see bench.sh list)"
    select_run
    say "watching run $RUN_ID until it ends$([ "$KEEP" = 0 ] && echo ', then fetching and deleting it')"
    if [ "$KEEP" = 0 ]; then
        UP_STARTED=1
        trap 'if [ "$UP_STARTED" = 1 ]; then say "running down"; cmd_down; fi' EXIT
    fi
    wait_for_end
}

case "$COMMAND" in
    report) (cd "$HERE" && uv run --quiet python -m report ${SELECTION[@]+"${SELECTION[@]}"}) ;;
    plan) cmd_plan ;;
    list) cmd_list ;;
    up) cmd_up ;;
    status) cmd_status ;;
    fetch) cmd_fetch ;;
    down) cmd_down ;;
    all) cmd_all ;;
    watch) cmd_watch ;;
    -h|--help|help) usage ;;
    *) usage; exit 2 ;;
esac
