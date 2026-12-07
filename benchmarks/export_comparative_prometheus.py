
import json
import urllib.parse
import urllib.request

from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "results" / "cp5" / "raw"
OUTPUT = ROOT / "results" / "cp5" / "prometheus"

PROMETHEUS = "http://localhost:9090"

STEP_SECONDS = 5
PADDING_SECONDS = 30


QUERIES = {

    # Monitoring health
    "target_health":
        "up",

    # API server request pressure
    "api_requests_total":
        "sum(apiserver_request_total)",

    "api_request_rate":
        "sum(rate(apiserver_request_total[1m]))",

    "api_requests_by_verb":
        "sum by (verb) (apiserver_request_total)",

    "job_api_requests":
        'sum by (verb) (apiserver_request_total'
        '{resource="jobs"})',

    "api_error_rate":
        'sum(rate(apiserver_request_total'
        '{code=~"5.."}[1m]))',

    "api_throttling_rate":
        'sum(rate(apiserver_request_total'
        '{code="429"}[1m]))',

    "api_p95_request_latency":
        "histogram_quantile(0.95, "
        "sum by (le) "
        "(rate(apiserver_request_duration_seconds_bucket[1m])))",

    "api_inflight_requests":
        "sum by (request_kind) "
        "(apiserver_current_inflight_requests)",

    # Kubernetes scheduler
    "scheduler_pending_pods":
        "sum by (queue) (scheduler_pending_pods)",

    "scheduler_attempts_total":
        "sum(scheduler_scheduling_attempt_duration_seconds_count)",

    "scheduler_attempt_rate":
        "sum(rate("
        "scheduler_scheduling_attempt_duration_seconds_count[1m]))",

    "scheduler_p95_latency":
        "histogram_quantile(0.95, "
        "sum by (le) "
        "(rate(scheduler_scheduling_attempt_duration_seconds_bucket[1m])))",

    "scheduler_attempts_by_result":
        "sum by (result) (scheduler_schedule_attempts_total)",

    # Controller work queues
    "controller_workqueue_depth":
        'workqueue_depth{job="kube-controller-manager"}',

    "controller_workqueue_adds":
        'workqueue_adds_total{job="kube-controller-manager"}',

    # Control-plane resource consumption
    "process_memory_bytes":
        "process_resident_memory_bytes",

    "process_cpu_seconds_total":
        "process_cpu_seconds_total",

    "process_cpu_usage":
        "rate(process_cpu_seconds_total[1m])",

    # Scrape overhead
    "scrape_duration_seconds":
        "scrape_duration_seconds",
}


def epoch(value):

    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    ).timestamp()


def iso(value):

    return datetime.fromtimestamp(
        value, timezone.utc
    ).isoformat()


def request(endpoint, params=None):

    url = f"{PROMETHEUS}{endpoint}"

    if params:
        url += "?" + urllib.parse.urlencode(params)

    with urllib.request.urlopen(
        url, timeout=30
    ) as response:

        result = json.load(response)

    if result.get("status") != "success":

        raise RuntimeError(
            json.dumps(result)
        )

    return result


def query_range(query, start, end):

    return request(
        "/api/v1/query_range",
        {
            "query": query,
            "start": start,
            "end": end,
            "step": STEP_SECONDS,
        },
    )


def main():

    OUTPUT.mkdir(
        parents=True,
        exist_ok=True,
    )

    targets = request("/api/v1/targets")

    (OUTPUT / "scrape-targets.json").write_text(
        json.dumps(targets, indent=2)
    )

    print("Prometheus connection successful")

    for target in targets["data"]["activeTargets"]:

        print(
            "Target:",
            target["labels"].get("job"),
            "| Health:",
            target["health"],
        )

    benchmarks = sorted(
        RAW.glob("benchmark-*.json")
    )

    if len(benchmarks) != 12:

        raise RuntimeError(
            f"Expected 12 benchmarks, found {len(benchmarks)}"
        )

    index = []
    errors = []

    for path in benchmarks:

        benchmark = json.loads(
            path.read_text()
        )

        run_id = benchmark["run_id"]
        experiment = benchmark["experiment"]
        trial = benchmark["trial"]

        configuration = json.loads(
            (RAW / f"experiment-{run_id}.json")
            .read_text()
        )

        actual_start = epoch(
            configuration["started_at"]
        )

        actual_end = epoch(
            benchmark["finished_at"]
        )

        start = actual_start - PADDING_SECONDS
        end = actual_end + PADDING_SECONDS

        print(
            f"\n=== {experiment} "
            f"Trial {trial} | {run_id} ==="
        )

        output = {
            "run_id": run_id,
            "experiment": experiment,
            "trial": trial,
            "actual_start": iso(actual_start),
            "actual_end": iso(actual_end),
            "query_start": iso(start),
            "query_end": iso(end),
            "step_seconds": STEP_SECONDS,
            "metrics": {},
        }

        missing = []

        for name, query in QUERIES.items():

            try:

                response = query_range(
                    query, start, end
                )

                series = response["data"]["result"]

                samples = sum(
                    len(item.get("values", []))
                    for item in series
                )

                print(
                    f"{name}: "
                    f"{len(series)} series, "
                    f"{samples} samples"
                )

                output["metrics"][name] = {
                    "query": query,
                    "series_count": len(series),
                    "sample_count": samples,
                    "response": response,
                }

                if samples == 0:
                    missing.append(name)

            except Exception as error:

                print(
                    f"ERROR {name}: {error}"
                )

                errors.append({
                    "run_id": run_id,
                    "metric": name,
                    "error": str(error),
                })

                output["metrics"][name] = {
                    "query": query,
                    "error": str(error),
                }

        destination = (
            OUTPUT / f"metrics-{run_id}.json"
        )

        destination.write_text(
            json.dumps(output, indent=2)
        )

        health = output["metrics"].get(
            "target_health", {}
        )

        health_series = (
            health.get("response", {})
            .get("data", {})
            .get("result", [])
        )

        coverage = []

        for series in health_series:

            values = [
                (ts, value)
                for ts, value in series.get("values", [])
                if actual_start <= ts <= actual_end
            ]

            coverage.append({
                "target": series["metric"],
                "samples_during_run": len(values),
                "healthy_samples": sum(
                    value == "1"
                    for _, value in values
                ),
            })

        index.append({
            "experiment": experiment,
            "trial": trial,
            "run_id": run_id,
            "file": destination.name,
            "empty_metrics": missing,
            "target_coverage": coverage,
        })

        print("Saved:", destination.name)

    (OUTPUT / "export-index.json").write_text(
        json.dumps(index, indent=2)
    )

    (OUTPUT / "export-errors.json").write_text(
        json.dumps(errors, indent=2)
    )

    print("\n=== EXPORT SUMMARY ===")
    print("Experiments processed:", len(index))
    print("Query errors:", len(errors))

    for item in index:

        print(
            item["experiment"],
            "Trial", item["trial"],
            "| Run:", item["run_id"],
            "| Empty metrics:", item["empty_metrics"],
            "| Targets:", len(item["target_coverage"]),
        )

    print("\nOutput directory:", OUTPUT)

    if errors:
        raise SystemExit(
            "Some queries failed. Partial evidence preserved."
        )


if __name__ == "__main__":
    main()
