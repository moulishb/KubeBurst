
import argparse
import hashlib
import json
import os
import socket
import time
from datetime import datetime, timezone


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def run_workload(workload_type, duration):
    started_at = timestamp()
    start = time.perf_counter()
    cpu_start = time.process_time()

    iterations = 0
    payload = b"kubeburst-scientific-workload"

    print(json.dumps({
        "event": "workload_started",
        "type": workload_type,
        "hostname": socket.gethostname(),
        "timestamp": started_at,
        "target_duration_seconds": duration
    }), flush=True)

    while time.perf_counter() - start < duration:
        for _ in range(1000):
            payload = hashlib.sha256(payload).digest()

        iterations += 1000

    elapsed = time.perf_counter() - start
    cpu_elapsed = time.process_time() - cpu_start

    result = {
        "event": "workload_completed",
        "type": workload_type,
        "hostname": socket.gethostname(),
        "pid": os.getpid(),
        "started_at": started_at,
        "finished_at": timestamp(),
        "wall_time_seconds": round(elapsed, 4),
        "cpu_time_seconds": round(cpu_elapsed, 4),
        "iterations": iterations,
        "iterations_per_second": round(iterations / elapsed, 2),
        "status": "success"
    }

    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--type",
        choices=["inference", "training"],
        required=True
    )

    parser.add_argument(
        "--duration",
        type=float,
        default=None
    )

    args = parser.parse_args()

    duration = args.duration

    if duration is None:
        duration = 3 if args.type == "inference" else 30

    if duration <= 0:
        parser.error("Duration must be positive")

    run_workload(args.type, duration)
