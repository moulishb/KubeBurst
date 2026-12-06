
import argparse
import csv
import statistics
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

METRICS = [
    "api_latency_ms",
    "controller_delay_ms",
    "scheduling_delay_ms",
    "container_startup_ms",
    "application_init_ms",
    "worker_duration_ms",
    "completion_delay_ms",
    "end_to_end_ms",
    "iterations_per_second",
]


def summarise(rows, label):
    print(f"\n=== {label} ===")
    print(f"Total workloads: {len(rows)}")

    successful = [
        row for row in rows
        if row["job_status"] == "Complete"
    ]

    print(f"Completed: {len(successful)}")

    for metric in METRICS:
        values = [
            float(row[metric])
            for row in successful
            if row[metric] != ""
            and float(row[metric]) >= 0
        ]

        if not values:
            print(f"{metric:26s} No valid data")
            continue

        print(
            f"{metric:26s}"
            f" mean={statistics.mean(values):12.2f}"
            f" median={statistics.median(values):12.2f}"
            f" min={min(values):12.2f}"
            f" max={max(values):12.2f}"
            f" n={len(values)}"
        )


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--input",
        type=Path,
        default=ROOT / "results/cp4/lifecycle.csv"
    )

    args = parser.parse_args()

    with args.input.open() as file:
        rows = list(csv.DictReader(file))

    if not rows:
        raise SystemExit("No workload records found")

    summarise(rows, "ALL WORKLOADS")

    for kind in ("inference", "training"):
        selected = [
            row for row in rows
            if row["workload_type"] == kind
        ]

        summarise(selected, kind.upper())

    run_ids = sorted({
        row["run_id"] for row in rows
    })

    for run_id in run_ids:
        for kind in ("inference", "training"):
            selected = [
                row for row in rows
                if row["run_id"] == run_id
                and row["workload_type"] == kind
            ]

            if selected:
                summarise(
                    selected,
                    f"RUN {run_id} - {kind.upper()}"
                )


if __name__ == "__main__":
    main()

