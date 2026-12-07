
#!/usr/bin/env bash

set -euo pipefail

cd "$(dirname "$0")/.."

EXPERIMENT="${1:?Provide E1, E2, E3 or E4}"
TRIAL="${2:?Provide trial number}"

NAMESPACE="kubeburst"
OUT="results/cp5/raw"
SOURCE="results/cp4/raw"

COUNT=20
CONCURRENCY=4
SEED=42

case "$EXPERIMENT" in
    E1)
        ADMISSION="native"
        MODE="burst"
        ;;
    E2)
        ADMISSION="shared"
        MODE="burst"
        ;;
    E3)
        ADMISSION="split"
        MODE="burst"
        ;;
    E4)
        ADMISSION="split"
        MODE="adaptive"
        ;;
    *)
        echo "Invalid experiment"
        exit 1
        ;;
esac

if [[ "$(kubectl config current-context)" != "kind-kubeburst" ]]; then
    echo "Incorrect Kubernetes context"
    exit 1
fi

mkdir -p "$OUT"
mkdir -p results/cp5/summaries

echo "========================================"
echo "Experiment: $EXPERIMENT"
echo "Trial: $TRIAL"
echo "Admission: $ADMISSION"
echo "Submission mode: $MODE"
echo "========================================"

free -h

TEMP_LOG=$(mktemp)
trap 'rm -f "$TEMP_LOG"' EXIT

STARTED_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ)

SUBMISSION_STATUS=0

python workloads/generator.py \
    --count "$COUNT" \
    --concurrency "$CONCURRENCY" \
    --rate 2 \
    --inference-ratio 0.6 \
    --mode "$MODE" \
    --admission "$ADMISSION" \
    --mix exact \
    --seed "$SEED" \
    | tee "$TEMP_LOG" || SUBMISSION_STATUS=$?

RUN_ID=$(awk '/^Run ID:/ {print $3}' "$TEMP_LOG")

if [[ -z "$RUN_ID" ]]; then
    echo "Could not determine Run ID"
    exit 1
fi

echo "Run ID: $RUN_ID"

cp "$TEMP_LOG" "$OUT/generator-$RUN_ID.log"

for FILE in \
    "submissions-$RUN_ID.jsonl" \
    "experiment-$RUN_ID.json"
do
    if [[ -f "$SOURCE/$FILE" ]]; then
        cp "$SOURCE/$FILE" "$OUT/$FILE"
    fi
done

WAIT_STATUS=0

kubectl wait \
    --for=condition=complete \
    jobs -n "$NAMESPACE" \
    -l "run-id=$RUN_ID" \
    --timeout=300s || WAIT_STATUS=$?

FINISHED_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ)

echo "Collecting experimental evidence"

kubectl get jobs \
    -n "$NAMESPACE" \
    -l "run-id=$RUN_ID" \
    -o json > "$OUT/jobs-$RUN_ID.json"

kubectl get pods \
    -n "$NAMESPACE" \
    -l "run-id=$RUN_ID" \
    -o json > "$OUT/pods-$RUN_ID.json"

kubectl get workloads \
    -n "$NAMESPACE" \
    -o json > "$OUT/workloads-$RUN_ID.json"

kubectl get clusterqueues -o json \
    > "$OUT/clusterqueues-$RUN_ID.json"

for JOB in $(kubectl get jobs \
    -n "$NAMESPACE" \
    -l "run-id=$RUN_ID" \
    -o jsonpath='{.items[*].metadata.name}')
do
    kubectl logs "job/$JOB" \
        -n "$NAMESPACE" \
        > "$OUT/$JOB.jsonl" || true
done

python - "$EXPERIMENT" "$TRIAL" "$RUN_ID" \
    "$STARTED_AT" "$FINISHED_AT" \
    "$SUBMISSION_STATUS" "$WAIT_STATUS" <<'PY'
import json
import sys
from pathlib import Path

experiment, trial, run_id, started, finished, submit, wait = sys.argv[1:]

metadata = {
    "experiment": experiment,
    "trial": int(trial),
    "run_id": run_id,
    "started_at": started,
    "finished_at": finished,
    "submission_exit_code": int(submit),
    "wait_exit_code": int(wait),
}

path = Path(
    f"results/cp5/raw/benchmark-{run_id}.json"
)

path.write_text(json.dumps(metadata, indent=2))
PY

if [[ "$SUBMISSION_STATUS" -ne 0 || "$WAIT_STATUS" -ne 0 ]]; then
    echo "Experiment unsuccessful"
    echo "Available evidence preserved"
    exit 1
fi

# Validate completion count and admission policy.

python - "$RUN_ID" "$ADMISSION" "$COUNT" <<'PY'
import json
import sys
from pathlib import Path

run_id, admission, count = sys.argv[1:]
root = Path("results/cp5/raw")

jobs = json.loads(
    (root / f"jobs-{run_id}.json").read_text()
)["items"]

workloads = json.loads(
    (root / f"workloads-{run_id}.json").read_text()
)["items"]

job_uids = {
    job["metadata"]["uid"] for job in jobs
}

managed = [
    workload for workload in workloads
    if any(
        owner.get("uid") in job_uids
        for owner in workload["metadata"].get(
            "ownerReferences", []
        )
    )
]

completed = sum(
    any(
        condition["type"] == "Complete"
        and condition["status"] == "True"
        for condition in job.get(
            "status", {}
        ).get("conditions", [])
    )
    for job in jobs
)

assert len(jobs) == int(count), "Incorrect Job count"
assert completed == int(count), "Incomplete Jobs"

if admission == "native":
    assert len(managed) == 0, "Native Jobs managed by Kueue"
else:
    assert len(managed) == int(count), "Missing Kueue Workloads"

print(f"Validated completed Jobs: {completed}/{count}")
print(f"Kueue-managed Workloads: {len(managed)}")
PY

# Collect standard lifecycle metrics.

python benchmarks/collect_metrics.py \
    --input "$OUT" \
    --run-id "$RUN_ID" \
    --output "results/cp5/lifecycle-$RUN_ID.csv"

# Collect admission metrics for managed workloads.

if [[ "$ADMISSION" != "native" ]]; then

    python benchmarks/collect_admission.py \
        --jobs "$OUT/jobs-$RUN_ID.json" \
        --workloads "$OUT/workloads-$RUN_ID.json" \
        --submissions "$OUT/submissions-$RUN_ID.jsonl" \
        --output "results/cp5/admission-$RUN_ID.csv"

fi

python benchmarks/summarise_metrics.py \
    --input "results/cp5/lifecycle-$RUN_ID.csv" \
    | tee "results/cp5/summaries/$EXPERIMENT-trial-$TRIAL-$RUN_ID.txt"

echo "=== INFRASTRUCTURE HEALTH ==="

kubectl get nodes
kubectl get localqueues -n "$NAMESPACE"
kubectl get pods -n monitoring
free -h

echo "Experiment: $EXPERIMENT"
echo "Trial: $TRIAL"
echo "Run ID: $RUN_ID"
echo "Benchmark completed successfully"
