
#!/usr/bin/env bash

set -euo pipefail

cd "$(dirname "$0")/.."

COUNT="${1:?Provide Job count}"
MODE="${2:?Provide steady or burst}"
SEED="${3:-42}"

OUT="results/cp4/raw"
NAMESPACE="kubeburst"

mkdir -p "$OUT"

if [[ "$(kubectl config current-context)" != "kind-kubeburst" ]]; then
    echo "Incorrect Kubernetes context"
    exit 1
fi

echo "=== BASELINE EXPERIMENT ==="
echo "Jobs: $COUNT"
echo "Mode: $MODE"
echo "Seed: $SEED"

free -h

TEMP_LOG=$(mktemp)
trap 'rm -f "$TEMP_LOG"' EXIT

python workloads/generator.py \
    --count "$COUNT" \
    --concurrency 4 \
    --rate 2 \
    --inference-ratio 0.6 \
    --mode "$MODE" \
    --mix exact \
    --seed "$SEED" \
    | tee "$TEMP_LOG"

RUN_ID=$(awk '/^Run ID:/ {print $3}' "$TEMP_LOG")

if [[ -z "$RUN_ID" ]]; then
    echo "Could not determine Run ID"
    exit 1
fi

echo "Collecting experiment: $RUN_ID"

WAIT_STATUS=0

kubectl wait \
    --for=condition=complete \
    jobs -n "$NAMESPACE" \
    -l "run-id=$RUN_ID" \
    --timeout=240s || WAIT_STATUS=$?

kubectl get jobs -n "$NAMESPACE" \
    -l "run-id=$RUN_ID" -o json \
    > "$OUT/jobs-$RUN_ID.json"

kubectl get pods -n "$NAMESPACE" \
    -l "run-id=$RUN_ID" -o json \
    > "$OUT/pods-$RUN_ID.json"

for JOB in $(kubectl get jobs \
    -n "$NAMESPACE" \
    -l "run-id=$RUN_ID" \
    -o jsonpath='{.items[*].metadata.name}')
do
    kubectl logs "job/$JOB" \
        -n "$NAMESPACE" \
        > "$OUT/$JOB.jsonl" || true
done

kubectl get jobs -n "$NAMESPACE" \
    -l "run-id=$RUN_ID"

if [[ "$WAIT_STATUS" -ne 0 ]]; then
    echo "Experiment did not complete successfully."
    echo "Available evidence has been preserved."
    exit 1
fi

python benchmarks/collect_metrics.py \
    --input "$OUT" \
    --run-id "$RUN_ID" \
    --output "results/cp4/lifecycle-$RUN_ID.csv"

echo "=== EXPERIMENT SUMMARY ==="

python benchmarks/summarise_metrics.py \
    --input "results/cp4/lifecycle-$RUN_ID.csv" \
    | tee "results/cp4/summary-$RUN_ID.txt"

echo "=== INFRASTRUCTURE HEALTH ==="

kubectl get nodes
kubectl get pods -n monitoring
free -h

echo "Experiment completed: $RUN_ID"
