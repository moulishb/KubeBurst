# KubeBurst: Investigating Kubernetes Control-Plane Behaviour Under Bursty Scientific Computing Workloads

An experimental evaluation of quota-based admission, workload differentiation and adaptive submission control

**Indreswar Balaji | December 2026 | Version 1.0**

Independent systems engineering research — not peer reviewed.

## Abstract
Scientific computing platforms frequently execute heterogeneous workloads with different resource requirements, execution durations and latency expectations. KubeBurst investigates the interaction between bursty submission, quota-based admission and workload completion using a local Kubernetes cluster, synthetic CPU workloads, Kueue and a custom latency-driven submission controller. Across 22 formal runs, 390 workloads completed successfully; the comparative phase comprised 240 workloads across four configurations. Differentiated queues reduced mean inference completion latency by 57.0% relative to shared admission, while increasing mean training latency by 24.7%. Adaptive submission reduced mean client-observed API latency by 49.5% and pooled P95 API latency by 57.7% relative to differentiated queues alone. However, client-side waiting offset improvements within the submitted lifecycle: overall mean completion latency increased by 0.15%. Native Kubernetes delivered the lowest completion latency in this environment. The results demonstrate why performance evaluation must account for the complete system boundary rather than isolated service metrics.

**Keywords:** Kubernetes, Kueue, admission control, backpressure, scheduling, performance engineering, scientific computing.

## 1. Introduction and research objectives
Scientific computing infrastructure must accommodate short-running interactive tasks and longer-running batch jobs. Kubernetes provides declarative orchestration, but API submission, admission, placement and execution are distinct stages. Regulating one stage may shift waiting elsewhere rather than eliminate it. Shared admission quotas may also create competition between workloads of different durations.

**Research question:** How do quota-based admission, differentiated workload queues and latency-driven adaptive submission affect API latency, admission waiting and total workload completion latency under bursty scientific computing workload patterns?

The project establishes a reproducible experimentation environment, characterises steady and burst submission, evaluates shared and differentiated quotas, implements adaptive submission, and measures the full lifecycle across repeated trials. Its contributions are a synthetic workload generator, admission configurations, a tested feedback controller, automated benchmark execution, a lifecycle measurement pipeline and a comparative dataset. It is not a replacement Kubernetes scheduler or a reproduction of a production GPU platform.

## 2. Technical background
Kubernetes Jobs describe batch computation. The API server accepts resource requests, the Job controller reconciles Jobs and creates Pods, and the default scheduler identifies feasible nodes and performs placement. Kueue controls whether a workload may proceed under its quota policy; it does not replace Pod placement [1–4]. LocalQueues provide namespace-level access to ClusterQueues, which define resource quotas; ResourceFlavors describe resource characteristics.

Shared quotas permit flexible allocation but can allow long tasks to occupy capacity needed by short tasks. Differentiated quotas reserve admission opportunities by class, at the cost of reduced flexibility. Client-side backpressure is a separate mechanism: it regulates when API requests are issued using observed latency. The KubeBurst controller combines additive concurrency increases, multiplicative decreases and pacing adjustments. Prometheus and Grafana provide supplementary infrastructure observations [5–6]; client records, Kubernetes resources and application logs form the primary evidence.

## 3. System architecture
The test environment is a single-node kind cluster running Kubernetes v1.32.2 under Windows/WSL2, with 12 logical CPUs, approximately 7.6 GiB of WSL memory and 2 GiB swap. Kueue v0.17.7, Prometheus v3.5.0 and Grafana v12.1.1 were used. Workers run in a Python 3.12 slim-based container image.

The logical flow is workload generator → submission controller → Kubernetes API server → admission (managed Jobs only) → Job reconciliation → Pod scheduling → execution. Native Jobs bypass Kueue. Client-observed API latency feeds back into the adaptive submission controller. Submission records, Job/Pod resources, Kueue Workload conditions and worker logs are correlated by run identifier and resource ownership. Prometheus independently observes control-plane components.

### 3.1 Synthetic workers
| Property | Inference | Training |
|---|---:|---:|
| Target duration | 3 s | 30 s |
| CPU request | 50m | 200m |
| CPU limit | 200m | 500m |
| Memory request | 32 MiB | 64 MiB |
| Memory limit | 64 MiB | 128 MiB |

Workers repeatedly calculate SHA-256 operations for a fixed duration, logging wall-clock timestamps, monotonic elapsed time, CPU time, iterations and iterations per second. These are synthetic CPU tasks, not actual model training or inference. Fixed-duration execution means throughput differences reflect work performed per second, not time to complete a fixed calculation.

### 3.2 Submission and admission policies
Steady submission spaces arrivals at a configured rate. Burst submission makes all requests eligible simultaneously, subject to a client concurrency limit. Adaptive submission also makes requests eligible simultaneously but regulates actual submission using feedback. The generator supports seeded workload composition, resource-budget checks, memory safeguards and explicit cluster context validation.

| Queue | CPU quota | Memory quota |
|---|---:|---:|
| Shared | 1 core | 512 MiB |
| Inference | 400m | 256 MiB |
| Training | 600m | 256 MiB |
| Combined split | 1 core | 512 MiB |

The managed configurations use BestEffortFIFO. The split quotas permit up to eight inference and three training workloads concurrently, subject to other constraints. No dynamic quota borrowing was configured. Quotas are based on resource requests and do not constitute physical CPU isolation.

### 3.3 Adaptive controller
The controller starts with a concurrency window of one (maximum four) and 100 ms pacing delay. If batch mean API latency falls below 15 ms, the window increases by one and pacing decreases by 50 ms, bounded at 50 ms. Above 30 ms, the window is halved using integer division (minimum one) and pacing doubles (maximum 1,000 ms). Otherwise the controller holds its settings. Submission errors trigger a stop decision. Each batch completes before the next feedback decision. Six unit tests validated increase, decrease, hold, upper and lower bounds, and failure behaviour. Live experiments demonstrated increasing and decreasing feedback decisions. These thresholds are heuristic, not theoretically optimised.

## 4. Experimental methodology
| Phase | Runs | Workloads |
|---|---:|---:|
| Baseline | 10 | 150 |
| Comparative | 12 | 240 |
| Total | 22 | 390 |

Pilot runs are excluded. The baseline used 5, 10 and 20 workloads under native steady and burst submission; the 20-workload configurations were repeated three times each.

| Configuration | Admission | Submission |
|---|---|---|
| E1 | Native | Burst |
| E2 | Shared Kueue | Burst |
| E3 | Differentiated Kueue | Burst |
| E4 | Differentiated Kueue | Adaptive |

Each comparative configuration used three trials of 20 Jobs: 12 inference and eight training, with seed 42, maximum client concurrency four and identical worker specifications. Runs were sequential with varied configuration order and a planned 30-second cooldown. Native baseline measurements were repeated after Kueue installation; E1 was validated as unmanaged by Kueue. Each architecture therefore contains 36 inference and 24 training observations.

Total latency is defined as client waiting plus submission-to-completion latency. Client waiting measures time between planned eligibility and actual request start. Admission waiting measures Job creation to Kueue admission and is already included in submission-to-completion latency. Native Jobs have no Kueue admission delay. Makespan is the maximum total latency within a burst run. The pipeline validates identities, configurations, counts, completion status and numerical measurements. All 240 comparative records passed the implemented checks. P95 uses the nearest-rank method; pooled percentiles are descriptive, not confidence intervals.

## 5. Baseline results
All 150 baseline workloads completed. The table summarises the three repeated 20-Job trials per submission mode.

| Metric | Steady | Burst | Change |
|---|---:|---:|---:|
| Mean API latency | 15.61 ms | 27.45 ms | +75.9% |
| Container startup | 0.98 s | 2.40 s | +144.1% |
| Inference latency | 8.41 s | 10.63 s | +26.5% |
| Training latency | 34.77 s | 36.01 s | +3.6% |
| Inference iterations/s | 193,189 | 160,332 | −17.0% |
| Training iterations/s | 549,769 | 492,926 | −10.3% |

Burst submission was associated with higher API and startup latency and lower computational throughput. Short tasks experienced larger relative completion overhead. These baseline completion measurements exclude pre-submission client waiting. The observations do not establish scheduler saturation or identify a single causal bottleneck.

## 6. Comparative results
All 240 Jobs completed. Values below aggregate three trials per architecture.

### 6.1 API request latency
| Architecture | Mean (ms) | P95 (ms) |
|---|---:|---:|
| E1 Native | 46.26 | 60.68 |
| E2 Shared | 78.28 | 187.49 |
| E3 Split | 59.87 | 132.55 |
| E4 Adaptive | 30.25 | 56.05 |

E4 reduced mean API latency by 49.5% and P95 by 57.7% relative to E3. The mean reduction appeared in all three corresponding trial numbers: 50.9%, 47.4% and 49.3% respectively. These are client-observed request latencies, not direct evidence of reduced server saturation.

### 6.2 Total workload completion latency
| Architecture | Inference (s) | Training (s) | Overall (s) |
|---|---:|---:|---:|
| E1 Native | 13.01 | 39.23 | 23.50 |
| E2 Shared | 38.98 | 57.34 | 46.32 |
| E3 Split | 16.74 | 71.52 | 38.65 |
| E4 Adaptive | 17.57 | 70.42 | 38.71 |

E3 improved inference latency by 57.0% compared with E2, but training latency increased by 24.7%. E4 increased mean inference latency by 5.0% relative to E3 and reduced mean training latency by approximately 1.5%. Overall mean latency increased by 0.15%, effectively unchanged descriptively. Native Kubernetes achieved the lowest total latency under the tested conditions.

### 6.3 Tail latency
| Architecture | P95 inference (s) | P95 training (s) |
|---|---:|---:|
| E1 | 14.06 | 41.06 |
| E2 | 71.39 | 86.39 |
| E3 | 28.15 | 115.15 |
| E4 | 25.43 | 113.43 |

Split admission reduced P95 inference latency by 60.6% relative to shared admission. Adaptive submission further reduced P95 inference latency by 9.7% relative to split admission, despite a higher mean. The small pooled samples limit interpretation of tail estimates.

### 6.4 Latency decomposition
| Architecture | Client (s) | Admission (s) | Other lifecycle (s) | Total (s) |
|---|---:|---:|---:|---:|
| E1 | 0.09 | 0.00 | 23.40 | 23.50 |
| E2 | 0.14 | 23.83 | 22.35 | 46.32 |
| E3 | 0.11 | 16.52 | 22.03 | 38.65 |
| E4 | 4.71 | 13.05 | 20.95 | 38.71 |

Rounding may affect sums. The other-lifecycle component is a residual rather than a directly measured independent stage. E4 reduced admission waiting by 21.0% and container startup by 32.3% relative to E3, but added 4.61 seconds of mean client waiting. The result illustrates redistribution of waiting rather than a net improvement in mean completion latency.

### 6.5 Throughput and makespan
| Architecture | Inference iterations/s | Training iterations/s | Mean makespan (s) |
|---|---:|---:|---:|
| E1 | 124,276 | 362,819 | 39.73 |
| E2 | 118,942 | 427,171 | 82.51 |
| E3 | 118,105 | 532,765 | 113.60 |
| E4 | 120,824 | 521,810 | 112.95 |

Differentiated queues exhibited higher training throughput than native or shared admission. Reduced simultaneous computational contention is a plausible explanation, not an isolated causal finding. Native execution finished batches substantially sooner. E4 did not materially improve makespan relative to E3. During all three E4 trials peak API concurrency was two; pacing reached one second in a representative trial. Adaptive submission took 10.06–15.54 seconds compared with 0.26–0.40 seconds for E3, exchanging rapid batch submission for lower individual request latency.

### 6.6 Monitoring coverage
Prometheus observed the API server, scheduler, controller-manager and itself. Nine comparative windows had approximately complete target-health sample coverage, one was partial and two lacked retained observations. All available target-health observations were healthy, but this does not establish continuous health between scrapes. An incorrect controller-manager label in the exporter was identified and corrected. Historical recovery was limited by the available data; the exact reason for missing early samples was not conclusively established. Workload evidence was collected independently. Monitoring is supplementary and does not support a complete comparison of control-plane saturation.

## 7. Discussion
Admission control is not inherently a latency optimisation. Native Kubernetes had sufficient capacity to execute the tested workloads without the restrictive Kueue quotas, delivering the lowest completion times. Shared and differentiated admission offer policy mechanisms that may be useful when resource allocation must be coordinated, but those mechanisms carry waiting costs.

Class differentiation improved inference responsiveness relative to shared admission by protecting quota from competing training tasks. Static partitioning restricted training concurrency, worsening batch completion. Dynamic borrowing might improve flexibility but was not evaluated.

Adaptive backpressure reduced client-observed API latency consistently across three trials. However, the larger pre-submission wait offset improvements within the workload lifecycle. Measuring latency only after submission would have concealed this cost. The best architecture depends on the objective: E1 minimised total completion time, E3 protected inference relative to E2, and E4 minimised individual API latency. Production decisions should explicitly consider service objectives, resource sharing, fairness and control-plane protection; none of these broader properties was comprehensively evaluated here.

## 8. Limitations and threats to validity
- Single-node local Kubernetes does not reproduce distributed placement, multi-node communication or failure behaviour.
- Synthetic CPU workers do not model GPU memory, accelerator topology, real model execution or distributed training communication.
- Fixed-duration workers measure throughput rather than fixed-work completion time.
- Three trials per architecture provide descriptive evidence only; workloads within each run are not independent replicates.
- Second-resolution Kubernetes timestamps, wall-clock adjustments and mixed clock sources limit lifecycle precision. Recorded zero delay does not imply instantaneous execution.
- Missing Prometheus windows, five-second scrapes and one-minute rate windows limit visibility into short bursts. Kueue-specific operational metrics were not collected throughout.
- Adaptive parameters are heuristic; no tuning study, stability analysis or fixed-pacing control was conducted. Concurrency and pacing effects cannot be isolated.
- Host activity, caches, accumulated objects and run ordering may influence observations.
- All formal workloads completed; saturation, outages, failure recovery and production reliability improvements were not demonstrated.

## 9. Future work
Potential extensions include multi-node and GPU-aware workloads, dynamic quota borrowing, fixed-work benchmarks, queue-aware feedback, larger replicated samples, persistent high-resolution monitoring and controlled saturation or failure experiments. These are outside the scope of this release.

## 10. Conclusion
KubeBurst evaluated 390 workloads across 22 formal runs. Burst submission increased observed API latency and orchestration overhead in baseline tests. Differentiated admission improved inference latency by 57.0% relative to shared admission at the cost of training latency. Adaptive submission reduced mean API latency by 49.5% and P95 by 57.7% relative to split queues, without a net improvement in overall mean completion latency. Native Kubernetes delivered the fastest completion under the tested conditions. The central conclusion is that optimisation must account for the full system boundary: reducing latency at one service boundary can merely redistribute waiting elsewhere.

## 11. Reproducibility and artefacts
| Repository location | Purpose |
|---|---|
| workloads/worker.py | Synthetic workload |
| workloads/generator.py | Submission generator |
| workloads/adaptive.py | Feedback controller |
| manifests/kueue/ | Admission configuration |
| manifests/monitoring/ | Monitoring setup |
| experiments/run_baseline.sh | Baseline execution |
| experiments/run_comparative.sh | Comparative execution |
| benchmarks/collect_metrics.py | Lifecycle measurements |
| benchmarks/collect_admission.py | Admission measurements |
| benchmarks/compare_architectures.py | Comparative analysis |
| benchmarks/export_comparative_prometheus.py | Monitoring export |
| tests/test_adaptive.py | Unit tests |
| results/cp4/ | Baseline evidence |
| results/cp5/ | Comparative evidence |

The comparative analyser produces comparative-workloads.csv (240 records), comparative-runs.csv (12 runs) and comparative-summary.csv (12 architecture/class groups). Reproduction requires the compatible cluster, worker image, admission manifests and Python dependencies. Verify exact setup instructions and availability of raw inputs against the final repository before claiming full public reproducibility.

## References
1. Kubernetes, Kubernetes Scheduler, v1.32 documentation. https://v1-32.docs.kubernetes.io/docs/concepts/scheduling-eviction/kube-scheduler/
2. Kubernetes, Run Jobs, v1.32 documentation. https://v1-32.docs.kubernetes.io/docs/tasks/job/
3. Kueue, Concepts. https://kueue.sigs.k8s.io/docs/concepts/
4. Kueue, ClusterQueue. https://kueue.sigs.k8s.io/docs/concepts/cluster_queue/
5. Prometheus, Histograms and Summaries. https://prometheus.io/docs/practices/histograms/
6. Prometheus, Configuration. https://prometheus.io/docs/prometheus/latest/configuration/configuration/

Experimental source: KubeBurst CP4 baseline comparisons, CP5 comparative-summary.csv and comparative-runs.csv, and the monitoring export diagnostics supplied by the author. References are retained from the prior report; external links have not been independently rechecked for this document conversion.
