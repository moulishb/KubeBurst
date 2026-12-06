
import csv
import json
import statistics

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "cp4"
RAW = RESULTS / "raw"

RUNS = [
    "01e0a532",
    "2e14bba5",
    "24ca4b2c",
    "bd3b1c25",
    "9cdea5ae",
    "7cac7d19",
    "3312035e",
    "a089da21",
    "6eaa9868",
    "a4e6307e",
]


def mean(rows, field):
    values = [
        float(row[field])
        for row in rows
        if row.get(field) not in ("", None)
        and float(row[field]) >= 0
    ]
    return round(statistics.mean(values), 3) if values else None


def analyse(run_id):
    experiment = json.loads(
        (RAW / f"experiment-{run_id}.json").read_text()
    )

    with (RESULTS / f"lifecycle-{run_id}.csv").open() as f:
        rows = list(csv.DictReader(f))

    submissions = [
        json.loads(line)
        for line in (
            RAW / f"submissions-{run_id}.jsonl"
        ).read_text().splitlines()
        if line.strip()
    ]

    completed = [
        row for row in rows
        if row["job_status"] == "Complete"
    ]

    inference = [
        row for row in completed
        if row["workload_type"] == "inference"
    ]

    training = [
        row for row in completed
        if row["workload_type"] == "training"
    ]

    configuration = experiment["configuration"]

    return {
        "run_id": run_id,
        "jobs": configuration["count"],
        "mode": configuration["mode"],
        "seed": configuration["seed"],
        "completed": len(completed),

        "peak_api_concurrency":
            experiment["peak_api_concurrency"],

        "mean_api_latency_ms":
            mean(submissions, "api_latency_ms"),

        "mean_client_queue_ms":
            mean(submissions, "client_queue_delay_ms"),

        "max_client_queue_ms": max(
            row["client_queue_delay_ms"]
            for row in submissions
        ),

        "submission_duration_ms": max(
            row["request_end_offset_ms"]
            for row in submissions
        ),

        "mean_container_startup_ms":
            mean(completed, "container_startup_ms"),

        "inference_e2e_ms":
            mean(inference, "end_to_end_ms"),

        "training_e2e_ms":
            mean(training, "end_to_end_ms"),

        "inference_throughput":
            mean(inference, "iterations_per_second"),

        "training_throughput":
            mean(training, "iterations_per_second"),
    }


def main():
    results = [analyse(run_id) for run_id in RUNS]

    output = RESULTS / "baseline-comparison.csv"

    with output.open("w") as f:
        writer = csv.DictWriter(
            f, fieldnames=results[0].keys()
        )
        writer.writeheader()
        writer.writerows(results)

    for result in results:
        print(json.dumps(result, indent=2))

    print(f"\nSaved comparison to {output}")


if __name__ == "__main__":
    main()
