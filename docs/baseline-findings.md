# KubeBurst — Native Kubernetes Baseline Evaluation

## Experimental environment

- Kubernetes v1.32.2, single-node kind cluster
- 12 logical CPUs and 7.6 GiB WSL memory
- Prometheus 3.5.0 and Grafana
- Synthetic CPU-based scientific computing workloads
- 60% inference and 40% training workload composition
- Maximum four concurrent submission threads
- Steady submission rate of two Jobs per second

## Experimental methodology

Ten controlled experiments were conducted across workload sizes of 5, 10 and 20 Jobs. The 20-Job configuration was repeated three times for each submission pattern.

All 150 baseline Jobs completed successfully.

## Principal findings

Comparing steady and burst submissions across the repeated 20-Job experiments:

| Metric | Steady | Burst |
|---|---:|---:|
| Mean API latency | 15.61 ms | 27.45 ms |
| Mean container startup | 0.98 s | 2.40 s |
| Inference end-to-end latency | 8.41 s | 10.63 s |
| Training end-to-end latency | 34.77 s | 36.01 s |

Burst submissions were associated with approximately 26.5% higher inference latency and 17.0% lower inference computational throughput.

Client-side queue accumulation was also observed when concurrent API requests occupied all available submission threads.

## Limitations

The experiments use synthetic, fixed-duration CPU workloads rather than actual GPU-based machine learning workloads.

The single-node environment limits generalisability to production distributed computing clusters. Kubernetes lifecycle timestamp resolution limits precise measurement of short scheduling delays.

The results demonstrate performance degradation associated with burst submissions, but do not establish scheduler saturation, unfair scheduling or a control-plane outage.

## Next investigation

Evaluate whether quota-based workload admission, differentiated workload queues and adaptive submission can reduce short-lived workload latency and orchestration pressure without imposing unacceptable admission delays or reducing computational throughput.
