
import argparse
import csv
import json

from datetime import datetime
from pathlib import Path


def timestamp(value):
    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )


def difference_ms(start, end):
    if not start or not end:
        return None

    return round(
        (timestamp(end) - timestamp(start))
        .total_seconds() * 1000,
        3,
    )


def condition_time(workload, condition_type):
    for condition in workload.get(
        "status", {}
    ).get("conditions", []):

        if (
            condition["type"] == condition_type
            and condition["status"] == "True"
        ):
            return condition["lastTransitionTime"]

    return None


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--jobs", required=True)
    parser.add_argument("--workloads", required=True)
    parser.add_argument("--submissions", required=True)
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    jobs = json.loads(
        Path(args.jobs).read_text()
    )["items"]

    workloads = json.loads(
        Path(args.workloads).read_text()
    )["items"]

    submissions = {
        row["job_name"]: row
        for row in (
            json.loads(line)
            for line in Path(
                args.submissions
            ).read_text().splitlines()
            if line.strip()
        )
    }

    workload_by_job_uid = {}

    for workload in workloads:
        for owner in workload["metadata"].get(
            "ownerReferences", []
        ):
            if owner["kind"] == "Job":
                workload_by_job_uid[
                    owner["uid"]
                ] = workload

    results = []

    for job in jobs:
        metadata = job["metadata"]
        status = job.get("status", {})
        name = metadata["name"]

        workload = workload_by_job_uid.get(
            metadata["uid"]
        )

        if workload is None:
            raise RuntimeError(
                f"No Kueue Workload found for {name}"
            )

        submission = submissions[name]

        created = metadata["creationTimestamp"]

        workload_created = workload[
            "metadata"
        ]["creationTimestamp"]

        reserved = condition_time(
            workload, "QuotaReserved"
        )

        admitted = condition_time(
            workload, "Admitted"
        )

        finished = status.get("completionTime")

        row = {
            "job_name": name,
            "workload_type": metadata[
                "labels"
            ]["workload-type"],
            "queue": workload["spec"]["queueName"],
            "job_created_at": created,
            "workload_created_at": workload_created,
            "quota_reserved_at": reserved,
            "admitted_at": admitted,
            "job_started_at": status.get("startTime"),
            "completed_at": finished,

            "workload_creation_ms": difference_ms(
                created, workload_created
            ),

            "quota_wait_ms": difference_ms(
                workload_created, reserved
            ),

            "admission_wait_ms": difference_ms(
                created, admitted
            ),

            "execution_lifecycle_ms": difference_ms(
                status.get("startTime"), finished
            ),

            "end_to_end_ms": difference_ms(
                submission["submitted_at"],
                finished,
            ),
        }

        results.append(row)

    if not results:
        raise RuntimeError("No Jobs found")

    destination = Path(args.output)

    destination.parent.mkdir(
        parents=True, exist_ok=True
    )

    with destination.open("w") as f:
        writer = csv.DictWriter(
            f, fieldnames=results[0].keys()
        )
        writer.writeheader()
        writer.writerows(results)

    for row in results:
        print(
            row["job_name"],
            "| Queue:", row["queue"],
            "| Admission wait:",
            row["admission_wait_ms"], "ms",
            "| End-to-end:",
            row["end_to_end_ms"], "ms",
        )

    print(f"\nRecords collected: {len(results)}")
    print(f"Saved to: {destination}")


if __name__ == "__main__":
    main()
