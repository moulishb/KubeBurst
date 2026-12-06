
import statistics
import time

from concurrent.futures import ThreadPoolExecutor


class AdaptiveController:

    def __init__(self, max_concurrency=4):
        self.max_concurrency = max_concurrency
        self.window = 1
        self.delay = 0.1

        self.low_latency_ms = 15
        self.high_latency_ms = 30

        self.history = []

    def observe(self, records):

        previous_window = self.window
        previous_delay = self.delay

        failed = any(
            row["status"] != "accepted"
            for row in records
        )

        latencies = [
            row["api_latency_ms"]
            for row in records
            if row.get("status") == "accepted"
            and row.get("api_latency_ms") is not None
        ]

        latency = (
            statistics.mean(latencies)
            if latencies else None
        )

        if failed:
            decision = "stop"

        elif latency is None:
            decision = "hold"

        elif latency > self.high_latency_ms:

            self.window = max(1, self.window // 2)
            self.delay = min(1.0, self.delay * 2)
            decision = "decrease"

        elif latency < self.low_latency_ms:

            self.window = min(
                self.max_concurrency,
                self.window + 1,
            )

            self.delay = max(
                0.05,
                self.delay - 0.05,
            )

            decision = "increase"

        else:
            decision = "hold"

        event = {
            "batch_size": len(records),
            "mean_api_latency_ms": latency,
            "previous_window": previous_window,
            "next_window": self.window,
            "previous_delay_seconds": previous_delay,
            "next_delay_seconds": self.delay,
            "decision": decision,
        }

        self.history.append(event)

        print(
            "ADAPTIVE:",
            f"latency={latency}",
            f"window={previous_window}->{self.window}",
            f"delay={self.delay:.2f}s",
            f"decision={decision}",
        )

        return decision


def run_adaptive(
    submit,
    jobs,
    workload_types,
    experiment_start,
    max_concurrency=4,
):

    controller = AdaptiveController(max_concurrency)

    results = []
    index = 0

    with ThreadPoolExecutor(
        max_workers=max_concurrency
    ) as executor:

        while index < len(jobs):

            end = min(
                index + controller.window,
                len(jobs),
            )

            futures = [
                executor.submit(
                    submit,
                    jobs[i],
                    workload_types[i],
                    experiment_start,
                )
                for i in range(index, end)
            ]

            batch = [
                future.result()
                for future in futures
            ]

            results.extend(batch)

            decision = controller.observe(batch)

            if decision == "stop":
                break

            index = end

            if index < len(jobs):
                time.sleep(controller.delay)

    return results, controller.history
