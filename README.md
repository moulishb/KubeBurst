# KubeBurst

**Investigating Kubernetes control-plane behaviour under bursty scientific computing workloads.**

An independent systems engineering project exploring quota-based workload admission, differentiated scheduling policies and adaptive client-side backpressure.

## Experimental highlights

| Metric | Result |
|---|---:|
| Formal experimental workloads | 390 |
| Experimental runs | 22 |
| Comparative architectures | 4 |
| Workload completion rate | 100% |
| Adaptive mean API latency reduction | 49.5% |
| Adaptive P95 API latency reduction | 57.7% |
| Differentiated-queue inference latency reduction | 57.0% |

## Research motivation

Scientific computing infrastructure frequently combines short-running inference tasks with longer-running training workloads.

KubeBurst investigates how bursty submissions, resource admission policies and adaptive feedback mechanisms influence Kubernetes orchestration performance.

The central research question is whether improvements in infrastructure-facing latency translate into improvements across the complete workload lifecycle.

## System architecture

```mermaid
flowchart TD
    A[Workload Generator] --> B[Submission Controller]
    B --> C[Kubernetes API Server]
    C -. API latency feedback .-> B
    C --> D[Native Admission]
    C --> E[Kueue Admission]
    E --> F[Shared Queue]
    E --> G[Inference Queue]
    E --> H[Training Queue]
    D --> I[Job Controller]
    F --> I
    G --> I
    H --> I
    I --> J[Kubernetes Scheduler]
    J --> K[Pod Execution]
    K --> L[Lifecycle Analysis]
    C -.-> M[Prometheus]
    J -.-> M
    M --> N[Grafana]
```

## Experimental configurations

| Experiment | Admission policy | Submission mode |
|---|---|---|
| E1 | Native Kubernetes | Burst |
| E2 | Shared Kueue quota | Burst |
| E3 | Differentiated Kueue quotas | Burst |
| E4 | Differentiated Kueue quotas | Adaptive |

Each comparative configuration was evaluated across three trials containing 20 workloads per trial.

## Key results

### API request latency

![API request latency](docs/research/figures/01-api-latency.png)

Adaptive submission reduced mean client-observed API latency from 59.87 ms to 30.25 ms relative to differentiated admission alone.

### Workload completion latency

![Workload latency](docs/research/figures/02-workload-latency.png)

Differentiated admission improved inference responsiveness compared with shared admission, at the expense of increased training latency.

### Understanding backpressure

![Latency decomposition](docs/research/figures/03-latency-decomposition.png)

The adaptive controller reduced API latency and admission waiting, but increased client-side waiting.

Overall mean workload completion latency remained approximately unchanged:

- Differentiated admission: 38.65 seconds.
- Adaptive submission: 38.71 seconds.

**Reducing latency at one system boundary does not necessarily reduce total workload latency.**

## Comparative results

| Architecture | Mean API latency | Inference latency | Training latency |
|---|---:|---:|---:|
| Native | 46.26 ms | 13.01 s | 39.23 s |
| Shared | 78.28 ms | 38.98 s | 57.34 s |
| Differentiated | 59.87 ms | 16.74 s | 71.52 s |
| Adaptive | 30.25 ms | 17.57 s | 70.42 s |

Workload completion latency includes client-side waiting.

Native Kubernetes achieved the lowest completion latency under the tested conditions.

## Technology stack

- Kubernetes v1.32.2
- kind
- Kueue v0.17.7
- Python
- Docker
- Prometheus
- Grafana
- pytest
- Matplotlib

## Engineering implementation

- Deterministic synthetic workload generator.
- Steady, burst and adaptive submission modes.
- Shared and differentiated resource admission policies.
- Latency-driven concurrency and pacing controller.
- Automated experiment execution and resource validation.
- Kubernetes workload lifecycle correlation.
- Admission latency measurement.
- Comparative performance analysis.
- Infrastructure monitoring and visualisation.

## Repository structure

```text
KubeBurst/
├── benchmarks/     # Collection and analysis utilities
├── docs/           # Research and technical documentation
├── experiments/    # Automated experiment runners
├── manifests/      # Kubernetes and Kueue configurations
├── results/        # Experimental datasets
├── tests/          # Adaptive controller unit tests
└── workloads/      # Generator, controller and workers
```

## Reproducing the analysis

From the repository root, with Python configured:

```bash
python benchmarks/compare_architectures.py
```

Generate publication figures:

```bash
python -m pip install matplotlib numpy
python benchmarks/generate_publication_figures.py
```

Run adaptive controller unit tests:

```bash
python -m pip install pytest
python -m pytest tests/test_adaptive.py -v
```

Reproducing live experiments additionally requires the configured kind cluster, workload container image and Kubernetes admission manifests.

## Research documentation

- [Full technical research report](docs/research/technical-report.md)
- [Download Word research report](docs/research/KubeBurst-Research-Report.docx)
- [Publication figures](docs/research/figures/)
- [Baseline experimental results](results/cp4/)
- [Comparative experimental results](results/cp5/comparative-summary.csv)
- [Individual comparative workload measurements](results/cp5/comparative-workloads.csv)
- [Run-level measurements](results/cp5/comparative-runs.csv)

## Limitations

This investigation uses a single-node local Kubernetes cluster and synthetic CPU-based computational workloads.

The results do not establish production control-plane saturation, GPU scheduling performance or outage prevention.

Historical Prometheus monitoring coverage is incomplete. Workload-level experimental measurements were collected independently.

Each comparative configuration was repeated three times. Results are descriptive and should not be generalised directly to production infrastructure.

## Conclusion

KubeBurst demonstrates the importance of evaluating orchestration policies across complete workload lifecycles.

Quota-based admission, workload differentiation and adaptive submission can improve specific performance metrics while introducing trade-offs elsewhere.

The experimental findings provide a foundation for further investigation into distributed scientific computing infrastructure.

## Author

**Moulishwaran balaji**

Independent systems engineering research — December 2026.