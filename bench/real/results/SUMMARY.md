# Real repository benchmark

Apple M3 Pro · 11 cores · 18 GiB · macOS-26.6.2-arm64-arm-64bit

18 scored batches, 252 observed commands and 7,886 foreground probes. Values give **median / p90** across completed trials. Job and probe percentiles are computed inside each trial first. Linear interpolation is used throughout. With two or three builds per batch and three trials per cell, p99 approximates the slowest job and the estimates are descriptive.

![Check latency, foreground launch time, peak memory and batch duration by policy](comparison.svg)

## Batch and job latency in seconds

| Workspaces | Policy | Makespan | Heavy p50 | Heavy p99 | Light p50 | Light p99 | HTTP p99 |
|---:|:---|---:|---:|---:|---:|---:|---:|
| 6 | unscheduled | 6.89 / 7.81 | 6.77 / 7.66 | 6.77 / 7.67 | 0.89 / 1.11 | 1.47 / 1.80 | 0.12 / 0.13 |
| 6 | fixed:2 | 7.75 / 8.23 | 6.82 / 7.33 | 7.47 / 7.92 | 4.11 / 4.40 | 7.36 / 7.92 | 0.28 / 0.29 |
| 6 | adaptive | 11.51 / 12.18 | 8.65 / 9.26 | 11.32 / 11.97 | 0.94 / 1.10 | 1.51 / 1.67 | 0.14 / 0.15 |
| 8 | unscheduled | 8.78 / 9.03 | 8.64 / 8.73 | 8.67 / 8.80 | 2.13 / 2.30 | 2.23 / 2.48 | 0.12 / 0.22 |
| 8 | fixed:2 | 12.60 / 13.13 | 7.25 / 7.76 | 12.18 / 12.70 | 7.04 / 7.59 | 7.99 / 8.46 | 0.34 / 0.35 |
| 8 | adaptive | 13.62 / 16.80 | 11.92 / 12.00 | 13.42 / 16.54 | 1.30 / 1.48 | 2.48 / 2.70 | 0.16 / 0.16 |

## Light checks in seconds

| Workspaces | Policy | tsc p50 | tsc p99 | pytest p50 | pytest p99 |
|---:|:---|---:|---:|---:|---:|
| 6 | unscheduled | 1.46 / 1.78 | 1.47 / 1.80 | 0.33 / 0.46 | 0.35 / 0.47 |
| 6 | fixed:2 | 4.01 / 4.28 | 7.12 / 7.64 | 4.21 / 4.51 | 7.30 / 7.86 |
| 6 | adaptive | 1.50 / 1.57 | 1.51 / 1.67 | 0.31 / 0.67 | 0.40 / 0.73 |
| 8 | unscheduled | 2.13 / 2.37 | 2.23 / 2.48 | 0.31 / 0.42 | 0.32 / 0.46 |
| 8 | fixed:2 | 7.04 / 7.59 | 8.00 / 8.47 | 4.14 / 4.58 | 7.14 / 7.69 |
| 8 | adaptive | 1.67 / 1.75 | 2.49 / 2.72 | 0.61 / 0.66 | 0.68 / 0.76 |

## Memory and responsiveness

| Workspaces | Policy | Peak RSS GiB | Swap rise MiB | Page-outs | Swap-out MiB | Probe p95 ms | Probe p99 ms |
|---:|:---|---:|---:|---:|---:|---:|---:|
| 6 | unscheduled | 1.45 / 1.53 | 0.0 / 113.5 | 142 / 152 | 0.0 / 113.5 | 5.65 / 9.68 | 10.84 / 16.73 |
| 6 | fixed:2 | 1.46 / 1.48 | 0.0 / 0.0 | 133 / 160 | 0.0 / 0.0 | 4.08 / 4.75 | 10.26 / 10.78 |
| 6 | adaptive | 0.94 / 0.94 | 0.0 / 0.0 | 109 / 156 | 0.0 / 0.0 | 4.01 / 4.18 | 7.56 / 9.17 |
| 8 | unscheduled | 1.95 / 1.95 | 0.0 / 0.0 | 100 / 100 | 0.0 / 0.0 | 7.16 / 8.08 | 18.79 / 19.98 |
| 8 | fixed:2 | 1.43 / 1.43 | 0.0 / 0.0 | 113 / 163 | 0.0 / 0.0 | 3.51 / 3.75 | 6.01 / 7.08 |
| 8 | adaptive | 1.34 / 1.34 | 0.0 / 0.0 | 147 / 189 | 0.0 / 0.0 | 3.66 / 3.84 | 9.52 / 9.79 |

## Completion and collisions

| Workspaces | Policy | Done | Aborts | Retries / batch | Total retries | Total redirects | Probes ≥100 ms |
|---:|:---|---:|---:|---:|---:|---:|---:|
| 6 | unscheduled | 3/3 | 0 | 5.0 / 5.0 | 15 | 0 | 0 |
| 6 | fixed:2 | 3/3 | 0 | 0.0 / 0.0 | 0 | 18 | 0 |
| 6 | adaptive | 3/3 | 0 | 0.0 / 0.0 | 0 | 18 | 0 |
| 8 | unscheduled | 3/3 | 0 | 7.0 / 7.0 | 21 | 0 | 0 |
| 8 | fixed:2 | 3/3 | 0 | 0.0 / 0.0 | 0 | 21 | 0 |
| 8 | adaptive | 3/3 | 0 | 0.0 / 0.0 | 0 | 24 | 0 |

## Trial ledger

| Trace | Status | Elapsed s | Peak RSS GiB | Swap rise MiB | Light p50 s | Probe p99 ms | Retries |
|:---|:---|---:|---:|---:|---:|---:|---:|
| [1-6-fixed2](1-6-fixed2.csv) | Done | 8.34 | 1.40 | 0.0 | 4.47 | 10.91 | 0 |
| [1-6-adaptive](1-6-adaptive.csv) | Done | 12.35 | 0.88 | 0.0 | 1.14 | 9.57 | 0 |
| [1-6-unscheduled](1-6-unscheduled.csv) | Done | 6.88 | 1.45 | 0.0 | 0.89 | 8.51 | 5 |
| [1-8-adaptive](1-8-adaptive.csv) | Done | 17.59 | 0.87 | 0.0 | 1.52 | 9.23 | 0 |
| [1-8-fixed2](1-8-fixed2.csv) | Done | 13.27 | 1.43 | 0.0 | 7.73 | 7.34 | 0 |
| [1-8-unscheduled](1-8-unscheduled.csv) | Done | 8.78 | 1.90 | 0.0 | 2.35 | 13.31 | 7 |
| [2-6-fixed2](2-6-fixed2.csv) | Done | 7.40 | 1.49 | 0.0 | 3.93 | 8.01 | 0 |
| [2-6-unscheduled](2-6-unscheduled.csv) | Done | 8.04 | 1.45 | 141.9 | 1.17 | 18.20 | 5 |
| [2-6-adaptive](2-6-adaptive.csv) | Done | 10.67 | 0.94 | 0.0 | 0.83 | 5.79 | 0 |
| [2-8-adaptive](2-8-adaptive.csv) | Done | 13.62 | 1.34 | 0.0 | 1.30 | 9.52 | 0 |
| [2-8-fixed2](2-8-fixed2.csv) | Done | 12.20 | 1.43 | 0.0 | 6.66 | 4.11 | 0 |
| [2-8-unscheduled](2-8-unscheduled.csv) | Done | 9.09 | 1.96 | 0.0 | 1.93 | 20.28 | 7 |
| [3-6-unscheduled](3-6-unscheduled.csv) | Done | 6.89 | 1.55 | 0.0 | 0.85 | 10.84 | 5 |
| [3-6-fixed2](3-6-fixed2.csv) | Done | 7.75 | 1.46 | 0.0 | 4.11 | 10.26 | 0 |
| [3-6-adaptive](3-6-adaptive.csv) | Done | 11.51 | 0.94 | 0.0 | 0.94 | 7.56 | 0 |
| [3-8-fixed2](3-8-fixed2.csv) | Done | 12.60 | 1.41 | 0.0 | 7.04 | 6.01 | 0 |
| [3-8-unscheduled](3-8-unscheduled.csv) | Done | 8.30 | 1.95 | 0.0 | 2.13 | 18.79 | 7 |
| [3-8-adaptive](3-8-adaptive.csv) | Done | 12.99 | 1.34 | 0.0 | 1.17 | 9.86 | 0 |

Heavy means a Cargo build. Light combines tsc and pytest. HTTP is a separate simultaneous wave. All job latencies start at their wave release. Probes time launching /usr/bin/true. Swap and paging are host-wide. See the [method](../README.md), [trial records](runs.jsonl), [machine details](machine.json) and [aggregate data](stats.json).
