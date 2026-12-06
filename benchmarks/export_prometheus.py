
import json
import urllib.parse
import urllib.request

from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "results" / "cp4" / "raw"
OUT = ROOT / "results" / "cp4" / "prometheus"

OUT.mkdir(parents=True, exist_ok=True)

BASE_URL = "http://localhost:9090"

QUERIES = {
    "api_request_rate":
        "sum(rate(apiserver_request_total[1m]))",

    "scheduler_queue_depth":
        "sum by (queue) (scheduler_pending_pods)",

    "scheduler_p95_seconds":
        "histogram_quantile(0.95, "
        "sum by (le) (rate("
        "scheduler_scheduling_attempt_duration_seconds_bucket[1m])))",

    "scheduler_attempt_rate":
        "sum(rate(scheduler_scheduling_attempt_duration_seconds_count[1m]))",

    "component_memory_bytes":
        "process_resident_memory_bytes",

    "target_health":
        "up",
}


def epoch(value):
    return datetime.fromisoformat(value).timestamp()


def main():
    for path in sorted(RAW.glob("experiment-*.json")):
        experiment = json.loads(path.read_text())

        run_id = experiment["run_id"]

        if "finished_at" not in experiment:
            continue

        start = epoch(experiment["started_at"]) - 60
        end = epoch(experiment["finished_at"]) + 240

        output = {
            "run_id": run_id,
            "start": start,
            "end": end,
            "step_seconds": 5,
            "metrics": {},
        }

        for name, query in QUERIES.items():
            parameters = urllib.parse.urlencode({
                "query": query,
                "start": start,
                "end": end,
                "step": "5s",
            })

            url = (
                BASE_URL + "/api/v1/query_range?"
                + parameters
            )

            with urllib.request.urlopen(url, timeout=30) as response:
                data = json.load(response)

            output["metrics"][name] = {
                "query": query,
                "response": data,
            }

            series = data.get("data", {}).get("result", [])

            print(run_id, name, "series:", len(series))

        destination = OUT / f"metrics-{run_id}.json"

        destination.write_text(
            json.dumps(output, indent=2)
        )

    print("Prometheus export complete.")


if __name__ == "__main__":
    main()
