
import argparse
import copy
import json
import random
import time
import uuid

from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import yaml
from kubernetes import client, config


NAMESPACE = "kubeburst"
CONTEXT = "kind-kubeburst"
ROOT = Path(__file__).resolve().parents[1]

MAX_JOBS = 5
MAX_CONCURRENCY = 2


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def build_job(workload_type, index, run_id):
    path = ROOT / "manifests" / f"{workload_type}-job.yaml"

    with path.open() as file:
        job = copy.deepcopy(yaml.safe_load(file))

    name = f"kb-{run_id}-{workload_type}-{index:03d}"

    job["metadata"]["name"] = name
    job["metadata"]["namespace"] = NAMESPACE
    job["metadata"]["labels"]["run-id"] = run_id

    job["spec"]["template"]["metadata"]["labels"][
        "run-id"
    ] = run_id

    return job


def submit_job(api, workload_type, index, run_id):
    job = build_job(workload_type, index, run_id)

    name = job["metadata"]["name"]

    started_at = timestamp()
    start = time.perf_counter()

    result = {
        "run_id": run_id,
        "job_name": name,
        "workload_type": workload_type,
        "submitted_at": started_at,
    }

    try:
        response = api.create_namespaced_job(
            namespace=NAMESPACE,
            body=job,
            _request_timeout=15,
        )

        result.update({
            "status": "accepted",
            "uid": response.metadata.uid,
        })

    except Exception as error:
        result.update({
            "status": "submission_error",
            "error": str(error),
        })

    result["api_latency_ms"] = round(
        (time.perf_counter() - start) * 1000,
        3,
    )

    return result


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--count", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--rate", type=float, default=1.0)
    parser.add_argument("--inference-ratio", type=float, default=0.7)
    parser.add_argument("--seed", type=int, default=42)

    args = parser.parse_args()

    if not 1 <= args.count <= MAX_JOBS:
        parser.error(f"count must be between 1 and {MAX_JOBS}")

    if not 1 <= args.concurrency <= MAX_CONCURRENCY:
        parser.error("concurrency must be between 1 and 2")

    if not 0 < args.rate <= 2:
        parser.error("rate must be greater than 0 and at most 2")

    if not 0 <= args.inference_ratio <= 1:
        parser.error("inference ratio must be between 0 and 1")

    config.load_kube_config(context=CONTEXT)

    configuration = client.Configuration.get_default_copy()
    configuration.retries = 0

    api = client.BatchV1Api(
        client.ApiClient(configuration)
    )

    existing = api.list_namespaced_job(
        namespace=NAMESPACE,
        label_selector="app=kubeburst",
        _request_timeout=10,
    )

    unfinished = [
        job for job in existing.items
        if not any(
            condition.status == "True"
            and condition.type in ("Complete", "Failed")
            for condition in (job.status.conditions or [])
        )
    ]

    if unfinished:
        parser.error("Previous workloads are still unfinished")

    random.seed(args.seed)
    run_id = uuid.uuid4().hex[:8]

    workload_types = [
        "inference"
        if random.random() < args.inference_ratio
        else "training"
        for _ in range(args.count)
    ]

    output_dir = ROOT / "results" / "cp3"
    output_dir.mkdir(parents=True, exist_ok=True)

    output_file = output_dir / f"submissions-{run_id}.jsonl"

    print(f"Run ID: {run_id}")
    print(f"Workload mix: {workload_types}")
    print(f"Results: {output_file}")

    futures = []

    with ThreadPoolExecutor(
        max_workers=args.concurrency
    ) as executor:

        start = time.perf_counter()

        for index, workload_type in enumerate(workload_types):
            target = start + index / args.rate
            time.sleep(max(0, target - time.perf_counter()))

            futures.append(
                executor.submit(
                    submit_job,
                    api,
                    workload_type,
                    index,
                    run_id,
                )
            )

        with output_file.open("w") as file:
            for future in futures:
                result = future.result()
                record = json.dumps(result)

                print(record, flush=True)
                file.write(record + "\n")
                file.flush()

    print("Submission phase finished.")


if __name__ == "__main__":
    main()
