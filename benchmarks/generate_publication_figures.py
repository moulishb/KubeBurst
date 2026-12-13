import csv
import statistics
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np


# Project paths

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "cp5"
OUTPUT = ROOT / "docs" / "research" / "figures"

OUTPUT.mkdir(parents=True, exist_ok=True)


def read_csv(path):
    with path.open(encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


summary = read_csv(
    RESULTS / "comparative-summary.csv"
)

runs = read_csv(
    RESULTS / "comparative-runs.csv"
)

baseline = read_csv(
    ROOT / "results" / "cp4" / "baseline-comparison.csv"
)

architectures = ["E1", "E2", "E3", "E4"]

labels = [
    "Native",
    "Shared",
    "Split",
    "Adaptive",
]

records = {
    (r["experiment"], r["workload_type"]): r
    for r in summary
}


# Publication styling

plt.rcParams.update({
    "font.size": 11,
    "axes.titlesize": 15,
    "axes.labelsize": 11,
    "figure.dpi": 150,
    "axes.spines.top": False,
    "axes.spines.right": False,
})


def metric(field, kind="all", divisor=1):

    return [
        float(records[(e, kind)][field]) / divisor
        for e in architectures
    ]


def save(fig, ax, name):

    ax.grid(axis="y", alpha=0.2)
    ax.set_axisbelow(True)

    fig.tight_layout()

    fig.savefig(
        OUTPUT / f"{name}.png",
        dpi=300,
        bbox_inches="tight",
    )

    fig.savefig(
        OUTPUT / f"{name}.svg",
        bbox_inches="tight",
    )

    plt.close(fig)

    print(f"Generated: {name}")


def grouped_bars(
    categories,
    first,
    second,
    first_label,
    second_label,
    title,
    ylabel,
    filename,
):

    x = np.arange(len(categories))
    width = 0.35

    fig, ax = plt.subplots(figsize=(9, 5))

    a = ax.bar(
        x - width / 2,
        first,
        width,
        label=first_label,
    )

    b = ax.bar(
        x + width / 2,
        second,
        width,
        label=second_label,
    )

    ax.bar_label(a, fmt="%.2f", padding=3)
    ax.bar_label(b, fmt="%.2f", padding=3)

    ax.set_xticks(x, categories)
    ax.set_title(title)
    ax.set_ylabel(ylabel)

    ax.set_ylim(
        0,
        max(max(first), max(second)) * 1.25,
    )

    ax.legend()

    save(fig, ax, filename)


# ==================================================
# FIGURE 1: API request latency
# ==================================================

grouped_bars(
    labels,
    metric("mean_api_latency_ms"),
    metric("p95_api_latency_ms"),
    "Mean",
    "P95",
    "Client-Observed API Request Latency",
    "Latency (ms)",
    "01-api-latency",
)


# ==================================================
# FIGURE 2: Workload completion latency
# ==================================================

grouped_bars(
    labels,
    metric(
        "mean_total_latency_ms",
        "inference",
        1000,
    ),
    metric(
        "mean_total_latency_ms",
        "training",
        1000,
    ),
    "Inference",
    "Training",
    "Mean Total Workload Completion Latency",
    "Latency (seconds)",
    "02-workload-latency",
)


# ==================================================
# FIGURE 3: Latency decomposition
# ==================================================

client = np.array(
    metric("mean_client_wait_ms", divisor=1000)
)

admission = np.array(
    metric("mean_admission_wait_ms", divisor=1000)
)

total = np.array(
    metric("mean_total_latency_ms", divisor=1000)
)

remaining = total - client - admission

fig, ax = plt.subplots(figsize=(9, 5))

ax.bar(
    labels,
    client,
    label="Client waiting",
)

ax.bar(
    labels,
    admission,
    bottom=client,
    label="Admission waiting",
)

ax.bar(
    labels,
    remaining,
    bottom=client + admission,
    label="Remaining lifecycle",
)

for i, value in enumerate(total):

    ax.text(
        i,
        value + 0.7,
        f"{value:.2f}s",
        ha="center",
    )

ax.set_title("Mean Workload Latency Decomposition")
ax.set_ylabel("Latency (seconds)")
ax.set_ylim(0, max(total) * 1.25)
ax.legend()

save(fig, ax, "03-latency-decomposition")


# ==================================================
# FIGURE 4: Adaptive controller repeatability
# ==================================================

by_trial = {
    (r["experiment"], int(r["trial"])): r
    for r in runs
}

grouped_bars(
    ["Trial 1", "Trial 2", "Trial 3"],
    [
        float(
            by_trial[("E3", t)]["mean_api_latency_ms"]
        )
        for t in (1, 2, 3)
    ],
    [
        float(
            by_trial[("E4", t)]["mean_api_latency_ms"]
        )
        for t in (1, 2, 3)
    ],
    "Differentiated",
    "Adaptive",
    "API Latency Across Repeated Trials",
    "Latency (ms)",
    "04-adaptive-repeatability",
)


# ==================================================
# FIGURE 5: Experiment makespan
# ==================================================

makespan = [
    statistics.mean(
        float(r["makespan_ms"]) / 1000
        for r in runs
        if r["experiment"] == e
    )
    for e in architectures
]

fig, ax = plt.subplots(figsize=(9, 5))

bars = ax.bar(labels, makespan)

ax.bar_label(bars, fmt="%.2f", padding=4)

ax.set_title("Mean Experiment Makespan")
ax.set_ylabel("Completion time (seconds)")
ax.set_ylim(0, max(makespan) * 1.2)

save(fig, ax, "05-experiment-makespan")


# ==================================================
# FIGURE 6: Baseline steady vs burst comparison
# ==================================================

def baseline_mean(mode, field):

    values = [
        float(r[field]) / 1000
        for r in baseline
        if int(r["jobs"]) == 20
        and r["mode"] == mode
    ]

    assert len(values) == 3, (
        f"Expected three {mode} baseline trials"
    )

    return statistics.mean(values)


grouped_bars(
    ["Inference", "Training"],
    [
        baseline_mean(
            "steady", "inference_e2e_ms"
        ),
        baseline_mean(
            "steady", "training_e2e_ms"
        ),
    ],
    [
        baseline_mean(
            "burst", "inference_e2e_ms"
        ),
        baseline_mean(
            "burst", "training_e2e_ms"
        ),
    ],
    "Steady",
    "Burst",
    "Baseline: Steady vs Bursty Submission",
    "Completion latency (seconds)",
    "06-baseline-comparison",
)


print("\nPublication figures generated successfully.")
print("Output:", OUTPUT)
