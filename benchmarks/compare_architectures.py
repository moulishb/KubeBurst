
import csv
import json
import math
import statistics

from pathlib import Path
from collections import defaultdict


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "cp5"
RAW = RESULTS / "raw"


def mean(values):
    return round(statistics.mean(values), 3)


def p95(values):
    ordered = sorted(values)
    index = math.ceil(0.95 * len(ordered)) - 1
    return round(ordered[index], 3)


def read_csv(path):
    with path.open() as file:
        return list(csv.DictReader(file))


def read_json(path):
    return json.loads(path.read_text())


def read_jsonl(path):
    return [
        json.loads(line)
        for line in path.read_text().splitlines()
        if line.strip()
    ]


def write_csv(path, rows):
    with path.open("w") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=rows[0].keys(),
        )

        writer.writeheader()
        writer.writerows(rows)


def summarise(rows):

    return {
        "jobs": len(rows),

        "mean_api_latency_ms": mean([
            r["api_latency_ms"] for r in rows
        ]),

        "p95_api_latency_ms": p95([
            r["api_latency_ms"] for r in rows
        ]),

        "mean_client_wait_ms": mean([
            r["client_wait_ms"] for r in rows
        ]),

        "mean_admission_wait_ms": mean([
            r["admission_wait_ms"] for r in rows
        ]),

        "mean_container_startup_ms": mean([
            r["container_startup_ms"] for r in rows
        ]),

        "mean_submission_to_completion_ms": mean([
            r["submission_to_completion_ms"]
            for r in rows
        ]),

        "mean_total_latency_ms": mean([
            r["total_latency_ms"] for r in rows
        ]),

        "p95_total_latency_ms": p95([
            r["total_latency_ms"] for r in rows
        ]),

        "max_total_latency_ms": max([
            r["total_latency_ms"] for r in rows
        ]),

        "mean_iterations_per_second": mean([
            r["iterations_per_second"] for r in rows
        ]),
    }


def main():

    all_rows = []
    run_rows = []
    seen = set()

    for path in sorted(
        RAW.glob("benchmark-*.json")
    ):

        benchmark = read_json(path)

        experiment = benchmark["experiment"]
        trial = benchmark["trial"]
        run_id = benchmark["run_id"]

        key = (experiment, trial)

        assert key not in seen, (
            f"Duplicate benchmark: {key}"
        )

        seen.add(key)

        assert benchmark["submission_exit_code"] == 0
        assert benchmark["wait_exit_code"] == 0

        configuration = read_json(
            RAW / f"experiment-{run_id}.json"
        )

        settings = configuration["configuration"]

        expected = {
            "E1": ("native", "burst"),
            "E2": ("shared", "burst"),
            "E3": ("split", "burst"),
            "E4": ("split", "adaptive"),
        }

        assert (
            settings["admission"],
            settings["mode"],
        ) == expected[experiment]

        assert settings["count"] == 20
        assert settings["seed"] == 42
        assert settings["concurrency"] == 4
        assert settings["inference_ratio"] == 0.6
        assert settings["mix"] == "exact"
        assert configuration["accepted"] == 20

        lifecycle = read_csv(
            RESULTS / f"lifecycle-{run_id}.csv"
        )

        submissions = {
            row["job_name"]: row
            for row in read_jsonl(
                RAW / f"submissions-{run_id}.jsonl"
            )
        }

        admission = {}

        if experiment != "E1":

            admission = {
                row["job_name"]: row
                for row in read_csv(
                    RESULTS / f"admission-{run_id}.csv"
                )
            }

            assert len(admission) == 20

        assert len(lifecycle) == 20
        assert len(submissions) == 20

        assert len({
            row["job_name"] for row in lifecycle
        }) == 20

        rows = []

        for item in lifecycle:

            name = item["job_name"]

            assert item["job_status"] == "Complete"
            assert item.get("clock_warning", "").strip().lower() in (
                "", "false", "0"
            ), f"Clock warning: {name}: {item.get('clock_warning')}"
            assert not item.get("data_warning")

            submission = submissions[name]

            assert submission["status"] == "accepted"

            client_wait = float(
                submission["client_queue_delay_ms"]
            )

            submission_latency = float(
                item["end_to_end_ms"]
            )

            admission_wait = (
                float(
                    admission[name]["admission_wait_ms"]
                )
                if experiment != "E1"
                else 0.0
            )

            row = {
                "experiment": experiment,
                "trial": trial,
                "run_id": run_id,
                "job_name": name,
                "workload_type": item["workload_type"],

                "api_latency_ms": float(
                    submission["api_latency_ms"]
                ),

                "client_wait_ms": client_wait,

                "admission_wait_ms": admission_wait,

                "container_startup_ms": float(
                    item["container_startup_ms"]
                ),

                "submission_to_completion_ms":
                    submission_latency,

                "total_latency_ms": round(
                    client_wait + submission_latency,
                    3,
                ),

                "iterations_per_second": float(
                    item["iterations_per_second"]
                ),
            }

            for metric, value in row.items():
                if isinstance(value, (int, float)):
                    assert math.isfinite(value)
                    assert value >= 0, (
                        f"Invalid metric: {name} {metric}"
                    )

            rows.append(row)

        assert sum(
            r["workload_type"] == "inference"
            for r in rows
        ) == 12

        assert sum(
            r["workload_type"] == "training"
            for r in rows
        ) == 8

        all_rows.extend(rows)

        run_rows.append({
            "experiment": experiment,
            "trial": trial,
            "run_id": run_id,

            "peak_api_concurrency":
                configuration["peak_api_concurrency"],

            "submission_duration_ms": max(
                r["request_end_offset_ms"]
                for r in submissions.values()
            ),

            "makespan_ms": max(
                r["total_latency_ms"] for r in rows
            ),

            **summarise(rows),
        })

        print(
            f"Validated {experiment} "
            f"trial {trial}: 20/20 Jobs"
        )

    expected_runs = {
        (experiment, trial)
        for experiment in ("E1", "E2", "E3", "E4")
        for trial in (1, 2, 3)
    }

    assert seen == expected_runs, (
        f"Missing: {expected_runs - seen}; "
        f"Unexpected: {seen - expected_runs}"
    )

    assert len(all_rows) == 240

    grouped = defaultdict(list)

    for row in all_rows:

        grouped[
            (row["experiment"], "all")
        ].append(row)

        grouped[
            (
                row["experiment"],
                row["workload_type"],
            )
        ].append(row)

    summary_rows = []

    for (experiment, kind), rows in sorted(
        grouped.items()
    ):

        summary_rows.append({
            "experiment": experiment,
            "workload_type": kind,
            **summarise(rows),
        })

    write_csv(
        RESULTS / "comparative-workloads.csv",
        all_rows,
    )

    write_csv(
        RESULTS / "comparative-runs.csv",
        run_rows,
    )

    write_csv(
        RESULTS / "comparative-summary.csv",
        summary_rows,
    )

    print("\n=== FINAL COMPARATIVE RESULTS ===")

    for row in summary_rows:
        print(json.dumps(row, indent=2))

    print("\nValidated experiments:", len(seen))
    print("Validated workloads:", len(all_rows))

    print("\nOutput files:")
    print("comparative-workloads.csv")
    print("comparative-runs.csv")
    print("comparative-summary.csv")


if __name__ == "__main__":
    main()
