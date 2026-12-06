
import argparse
import copy
import json
import math
import random
import time
import uuid

from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

import yaml

from kubernetes import client, config
from kubernetes.utils.quantity import parse_quantity

from adaptive import run_adaptive


NAMESPACE = "kubeburst"
CONTEXT = "kind-kubeburst"
ROOT = Path(__file__).resolve().parents[1]

MAX_JOBS = 50
MAX_CONCURRENCY = 8
MAX_RATE = 20

MAX_CPU_CORES = 8
MAX_MEMORY_MIB = 2048
MIN_AVAILABLE_MEMORY_MIB = 3072


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def build_job(
    workload_type,
    index,
    run_id,
    admission="native",
):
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

    if admission == "shared":
        queue_name = "kubeburst-shared"

    elif admission == "split":
        queue_name = f"kubeburst-{workload_type}"

    else:
        queue_name = None

    if queue_name is not None:
        job["metadata"]["labels"][
            "kueue.x-k8s.io/queue-name"
        ] = queue_name

        job["spec"]["suspend"] = True

    job["metadata"]["labels"][
        "admission-policy"
    ] = admission

    return job


def generate_mix(args):
    rng = random.Random(args.seed)

    if args.mix == "exact":

        inference_count = int(
            args.count * args.inference_ratio + 0.5
        )

        workloads = (
            ["inference"] * inference_count
            + ["training"] * (
                args.count - inference_count
            )
        )

        rng.shuffle(workloads)

    else:

        workloads = [
            "inference"
            if rng.random() < args.inference_ratio
            else "training"
            for _ in range(args.count)
        ]

    return workloads


def calculate_budget(jobs):

    cpu_requests = 0
    cpu_limits = 0

    memory_requests = 0
    memory_limits = 0

    for job in jobs:

        containers = job["spec"]["template"]["spec"][
            "containers"
        ]

        for container in containers:

            resources = container["resources"]

            cpu_requests += float(
                parse_quantity(
                    resources["requests"]["cpu"]
                )
            )

            cpu_limits += float(
                parse_quantity(
                    resources["limits"]["cpu"]
                )
            )

            memory_requests += float(
                parse_quantity(
                    resources["requests"]["memory"]
                )
            )

            memory_limits += float(
                parse_quantity(
                    resources["limits"]["memory"]
                )
            )

    return {
        "cpu_requests_cores": round(cpu_requests, 3),
        "cpu_limits_cores": round(cpu_limits, 3),
        "memory_requests_mib": memory_requests / 1024**2,
        "memory_limits_mib": memory_limits / 1024**2,
    }


def available_memory_mib():

    with open("/proc/meminfo") as file:

        for line in file:

            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1024

    raise RuntimeError(
        "Cannot determine available memory"
    )


def submit_job(
    api,
    job,
    workload_type,
    run_id,
    planned_time,
    experiment_start,
):

    name = job["metadata"]["name"]

    started_at = timestamp()
    start = time.perf_counter()

    result = {
        "run_id": run_id,
        "job_name": name,
        "workload_type": workload_type,
        "submitted_at": started_at,

        "planned_offset_ms": round(
            (planned_time - experiment_start) * 1000,
            3,
        ),

        "request_start_offset_ms": round(
            (start - experiment_start) * 1000,
            3,
        ),

        "client_queue_delay_ms": round(
            max(0, start - planned_time) * 1000,
            3,
        ),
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

    end = time.perf_counter()

    result["api_latency_ms"] = round(
        (end - start) * 1000,
        3,
    )

    result["request_end_offset_ms"] = round(
        (end - experiment_start) * 1000,
        3,
    )

    result["response_at"] = timestamp()

    return result


def peak_concurrency(records):

    events = []

    for record in records:

        start = record["request_start_offset_ms"]
        end = record["request_end_offset_ms"]

        if end > start:

            events.append((start, 1))
            events.append((end, -1))

    active = 0
    peak = 0

    for _, change in sorted(events):

        active += change
        peak = max(peak, active)

    return peak


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--count",
        type=int,
        default=5,
    )

    parser.add_argument(
        "--concurrency",
        type=int,
        default=2,
    )

    parser.add_argument(
        "--rate",
        type=float,
        default=2.0,
    )

    parser.add_argument(
        "--inference-ratio",
        type=float,
        default=0.6,
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=42,
    )

    parser.add_argument(
        "--mode",
        choices=["steady", "burst", "adaptive"],
        default="steady",
    )

    parser.add_argument(
        "--mix",
        choices=["exact", "random"],
        default="exact",
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
    )

    parser.add_argument(
        "--admission",
        choices=["native", "shared", "split"],
        default="native",
    )

    args = parser.parse_args()

    # -----------------------------------------
    # Argument validation
    # -----------------------------------------

    if not 1 <= args.count <= MAX_JOBS:

        parser.error("Invalid Job count")

    if not 1 <= args.concurrency <= MAX_CONCURRENCY:

        parser.error("Invalid concurrency")

    if (
        not math.isfinite(args.rate)
        or not 0 < args.rate <= MAX_RATE
    ):

        parser.error("Invalid submission rate")

    if not 0 <= args.inference_ratio <= 1:

        parser.error("Invalid inference ratio")

    # -----------------------------------------
    # Generate reproducible workload mixture
    # -----------------------------------------

    run_id = uuid.uuid4().hex[:8]

    workloads = generate_mix(args)

    jobs = [
        build_job(
            kind,
            index,
            run_id,
            args.admission,
        )
        for index, kind in enumerate(workloads)
    ]

    budget = calculate_budget(jobs)

    print(f"Run ID: {run_id}")
    print(f"Mode: {args.mode}")
    print(f"Admission policy: {args.admission}")
    print(f"Inference Jobs: {workloads.count('inference')}")
    print(f"Training Jobs: {workloads.count('training')}")
    print(f"Workload order: {workloads}")
    print(f"Resource budget: {json.dumps(budget)}")

    # -----------------------------------------
    # Resource safety checks
    # -----------------------------------------

    if budget["cpu_limits_cores"] > MAX_CPU_CORES:

        parser.error("CPU safety budget exceeded")

    if budget["memory_limits_mib"] > MAX_MEMORY_MIB:

        parser.error("Memory safety budget exceeded")

    if args.dry_run:

        print(
            "Dry run complete. No Jobs submitted."
        )

        return

    memory = available_memory_mib()

    if memory < MIN_AVAILABLE_MEMORY_MIB:

        parser.error(
            "Insufficient available host memory"
        )

    if memory - budget["memory_limits_mib"] < 1024:

        parser.error(
            "Insufficient projected memory headroom"
        )

    # -----------------------------------------
    # Kubernetes API connection
    # -----------------------------------------

    config.load_kube_config(context=CONTEXT)

    configuration = (
        client.Configuration.get_default_copy()
    )

    configuration.retries = 0

    api_client = client.ApiClient(configuration)

    api = client.BatchV1Api(api_client)

    try:

        existing = api.list_namespaced_job(
            namespace=NAMESPACE,
            label_selector="app=kubeburst",
            _request_timeout=10,
        )

        unfinished = [
            job for job in existing.items
            if not any(
                condition.status == "True"
                and condition.type in (
                    "Complete",
                    "Failed",
                )
                for condition in (
                    job.status.conditions or []
                )
            )
        ]

        if unfinished:

            parser.error(
                "Previous workloads are still unfinished"
            )

        # -----------------------------------------
        # Experiment output configuration
        # -----------------------------------------

        output_dir = ROOT / "results" / "cp4" / "raw"

        output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        output_file = (
            output_dir
            / f"submissions-{run_id}.jsonl"
        )

        config_file = (
            output_dir
            / f"experiment-{run_id}.json"
        )

        experiment = {
            "run_id": run_id,
            "configuration": vars(args),
            "workload_order": workloads,
            "resource_budget": budget,
            "available_memory_mib": memory,
            "started_at": timestamp(),
        }

        config_file.write_text(
            json.dumps(experiment, indent=2)
        )

        records = []
        futures = []
        adaptive_history = []

        write_lock = Lock()

        print(
            f"Results: {output_file}",
            flush=True,
        )

        # -----------------------------------------
        # Workload submission execution
        # -----------------------------------------

        with output_file.open("w") as file:

            def save_record(result):

                record = json.dumps(result)

                with write_lock:

                    print(record, flush=True)

                    file.write(record + "\n")
                    file.flush()

            start = time.perf_counter()

            # =====================================
            # ADAPTIVE SUBMISSION MODE
            # =====================================

            if args.mode == "adaptive":

                def adaptive_submit(
                    job,
                    workload_type,
                    experiment_start,
                ):

                    result = submit_job(
                        api,
                        job,
                        workload_type,
                        run_id,
                        experiment_start,
                        experiment_start,
                    )

                    save_record(result)

                    return result

                records, adaptive_history = run_adaptive(
                    submit=adaptive_submit,
                    jobs=jobs,
                    workload_types=workloads,
                    experiment_start=start,
                    max_concurrency=args.concurrency,
                )

            # =====================================
            # STEADY AND BURST SUBMISSION MODES
            # =====================================

            else:

                with ThreadPoolExecutor(
                    max_workers=args.concurrency
                ) as executor:

                    for index, (kind, job) in enumerate(
                        zip(workloads, jobs)
                    ):

                        if args.mode == "burst":

                            target = start

                        else:

                            target = (
                                start
                                + index / args.rate
                            )

                        time.sleep(
                            max(
                                0,
                                target - time.perf_counter(),
                            )
                        )

                        futures.append(
                            executor.submit(
                                submit_job,
                                api,
                                job,
                                kind,
                                run_id,
                                target,
                                start,
                            )
                        )

                    for future in futures:

                        result = future.result()

                        records.append(result)

                        save_record(result)

        # -----------------------------------------
        # Experiment summary
        # -----------------------------------------

        accepted = sum(
            record["status"] == "accepted"
            for record in records
        )

        peak = peak_concurrency(records)

        unsubmitted = len(jobs) - len(records)

        experiment.update({
            "finished_at": timestamp(),
            "accepted": accepted,
            "submission_errors": len(records) - accepted,
            "unsubmitted_jobs": unsubmitted,
            "peak_api_concurrency": peak,
            "adaptive_history": adaptive_history,
        })

        config_file.write_text(
            json.dumps(experiment, indent=2)
        )

        print("\n=== SUBMISSION SUMMARY ===")

        print(
            f"Accepted: {accepted}/{args.count}"
        )

        print(
            f"Configured concurrency: {args.concurrency}"
        )

        print(
            f"Observed peak API concurrency: {peak}"
        )

        print(
            f"Unsubmitted Jobs: {unsubmitted}"
        )

        print(
            f"Adaptive feedback cycles: "
            f"{len(adaptive_history)}"
        )

        print(
            f"Experiment configuration: {config_file}"
        )

        if accepted != args.count:

            raise SystemExit(
                "Submission errors or unsubmitted Jobs "
                "detected. Inspect results."
            )

    finally:

        api_client.close()


if __name__ == "__main__":
    main()
