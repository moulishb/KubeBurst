
import argparse
import csv
import json
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_json(path):
    with path.open() as file:
        return json.load(file)


def load_jsonl(path):
    with path.open() as file:
        return [
            json.loads(line)
            for line in file
            if line.strip()
        ]


def parse_timestamp(value):
    if not value:
        return None

    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )


def elapsed_ms(start, end):
    start = parse_timestamp(start)
    end = parse_timestamp(end)

    if start is None or end is None:
        return None

    return round(
        (end - start).total_seconds() * 1000,
        3
    )


def get_scheduled_at(pod):
    conditions = pod.get("status", {}).get(
        "conditions", []
    )

    for condition in conditions:
        if (
            condition["type"] == "PodScheduled"
            and condition["status"] == "True"
        ):
            return condition.get("lastTransitionTime")

    return None


def get_container_state(pod):
    containers = pod.get("status", {}).get(
        "containerStatuses", []
    )

    for container in containers:
        if container["name"] == "worker":
            return container.get(
                "state", {}
            ).get("terminated", {})

    return {}


def collect_run(run_id, data_dir):
    submissions = load_jsonl(
        data_dir / f"submissions-{run_id}.jsonl"
    )

    jobs = load_json(
        data_dir / f"jobs-{run_id}.json"
    )["items"]

    pods = load_json(
        data_dir / f"pods-{run_id}.json"
    )["items"]

    jobs_by_name = {
        job["metadata"]["name"]: job
        for job in jobs
    }

    pods_by_job = {}

    for pod in pods:
        for owner in pod["metadata"].get(
            "ownerReferences", []
        ):
            if owner["kind"] == "Job":
                pods_by_job.setdefault(
                    owner["name"], []
                ).append(pod)

    rows = []

    for submission in submissions:
        name = submission["job_name"]

        row = {
            "run_id": run_id,
            "job_name": name,
            "workload_type": submission["workload_type"],
            "submission_status": submission["status"],
            "api_latency_ms": submission["api_latency_ms"],
            "job_status": "Unknown",
            "controller_delay_ms": None,
            "scheduling_delay_ms": None,
            "container_startup_ms": None,
            "application_init_ms": None,
            "worker_duration_ms": None,
            "completion_delay_ms": None,
            "end_to_end_ms": None,
            "cpu_time_seconds": None,
            "iterations": None,
            "iterations_per_second": None,
            "clock_warning": False,
            "data_warning": "",
        }

        job = jobs_by_name.get(name)
        matching_pods = pods_by_job.get(name, [])

        if job is None:
            row["data_warning"] = "Missing Job metadata"
            rows.append(row)
            continue

        job_status = job.get("status", {})

        for condition in job_status.get("conditions", []):
            if condition["status"] == "True":
                if condition["type"] in (
                    "Complete", "Failed"
                ):
                    row["job_status"] = condition["type"]

        job_created = job["metadata"]["creationTimestamp"]
        job_completed = job_status.get("completionTime")

        row["end_to_end_ms"] = elapsed_ms(
            submission["submitted_at"],
            job_completed
        )

        if len(matching_pods) != 1:
            row["data_warning"] = (
                f"Expected one Pod, found {len(matching_pods)}"
            )
            rows.append(row)
            continue

        pod = matching_pods[0]

        pod_created = pod["metadata"]["creationTimestamp"]
        pod_scheduled = get_scheduled_at(pod)

        container = get_container_state(pod)
        container_started = container.get("startedAt")
        container_finished = container.get("finishedAt")

        row["controller_delay_ms"] = elapsed_ms(
            job_created, pod_created
        )

        row["scheduling_delay_ms"] = elapsed_ms(
            pod_created, pod_scheduled
        )

        row["container_startup_ms"] = elapsed_ms(
            pod_scheduled, container_started
        )

        row["completion_delay_ms"] = elapsed_ms(
            container_finished, job_completed
        )

        log_path = data_dir / f"{name}.jsonl"

        if log_path.exists():
            records = load_jsonl(log_path)

            completed = next(
                (
                    record for record in records
                    if record.get("event")
                    == "workload_completed"
                ),
                None
            )

            if completed:
                row["application_init_ms"] = elapsed_ms(
                    container_started,
                    completed.get("started_at")
                )

                row["worker_duration_ms"] = round(
                    completed["wall_time_seconds"] * 1000,
                    3
                )

                row["cpu_time_seconds"] = completed[
                    "cpu_time_seconds"
                ]

                row["iterations"] = completed["iterations"]

                row["iterations_per_second"] = completed[
                    "iterations_per_second"
                ]

            else:
                row["data_warning"] = "Missing completion log"

        else:
            row["data_warning"] = "Missing worker log"

        timing_fields = [
            key for key in row
            if key.endswith("_ms")
        ]

        row["clock_warning"] = any(
            row[key] is not None and row[key] < 0
            for key in timing_fields
        )

        rows.append(row)

    return rows


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--input",
        type=Path,
        default=ROOT / "results" / "cp3"
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "results" / "cp4" / "lifecycle.csv"
    )

    parser.add_argument(
        "--run-id",
        default=None
    )

    args = parser.parse_args()

    if args.run_id:
        run_ids = [args.run_id]
    else:
        run_ids = sorted(
            path.stem.removeprefix("submissions-")
            for path in args.input.glob(
                "submissions-*.jsonl"
            )
        )

    rows = []

    for run_id in run_ids:
        run_rows = collect_run(run_id, args.input)
        rows.extend(run_rows)

        print(
            f"Run {run_id}: "
            f"{len(run_rows)} workloads collected"
        )

    if not rows:
        raise SystemExit("No workload records found")

    args.output.parent.mkdir(
        parents=True, exist_ok=True
    )

    with args.output.open("w", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0].keys())
        )

        writer.writeheader()
        writer.writerows(rows)

    completed = sum(
        row["job_status"] == "Complete"
        for row in rows
    )

    warnings = sum(
        bool(row["data_warning"])
        or row["clock_warning"]
        for row in rows
    )

    print(f"Total workloads: {len(rows)}")
    print(f"Completed: {completed}")
    print(f"Records with warnings: {warnings}")
    print(f"Metrics saved to: {args.output}")


if __name__ == "__main__":
    main()
