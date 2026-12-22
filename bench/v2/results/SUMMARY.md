# Delta-reservation benchmark

Apple M3 Pro · 11 cores · 18 GiB · macOS-26.6.2-arm64-arm-64bit · Version 5.5.4

Each entry is **median / p90 across trials** unless marked as a count. Job p50 and p99 include queue time from the common release. Foreground percentiles use the process-launch probe. Percentiles are computed within each batch first. A four-job p99 is close to the slowest job. With three trials per cell, all tail estimates are descriptive.

**†** Historical uniform unscheduled baselines come from the [previous heavy run](../../heavy/results/SUMMARY.md). All four were cancelled at critical pressure. The current run did not repeat them. Timing and job statistics require completion. For resource and probe statistics, a star marks interrupted windows only, used when a cell has no completions. A dash means no measurement. See the per-trial log below for every cancellation.

![Batch results](comparison.svg)

## Completion and job latency in seconds

| Storm | Policy | Done | Makespan | Heavy p50 | Heavy p99 | Light p50 | Light p99 |
|:---|:---|---:|---:|---:|---:|---:|---:|
| Uniform · 6 | Unscheduled † | 0/2 | — | — | — | — | — |
| Uniform · 6 | Fixed N=2 | 3/3 | 17.36 / 17.40 | 11.56 / 11.59 | 17.36 / 17.40 | — | — |
| Uniform · 6 | Fixed N=3 | 3/3 | 14.90 / 15.63 | 11.37 / 11.73 | 14.89 / 15.63 | — | — |
| Uniform · 6 | Adaptive v2 | 3/3 | 15.10 / 16.00 | 11.49 / 11.94 | 15.10 / 15.99 | — | — |
| Uniform · 8 | Unscheduled † | 0/2 | — | — | — | — | — |
| Uniform · 8 | Fixed N=2 | 3/3 | 23.26 / 24.31 | 14.53 / 15.39 | 23.26 / 24.31 | — | — |
| Uniform · 8 | Fixed N=3 | 3/3 | 20.80 / 21.61 | 14.99 / 15.76 | 20.80 / 21.60 | — | — |
| Uniform · 8 | Adaptive v2 | 3/3 | 22.38 / 31.74 | 16.09 / 18.91 | 22.35 / 31.61 | — | — |
| Mixed · 8 | Unscheduled | 3/3 | 10.39 / 10.97 | 10.25 / 10.87 | 10.39 / 10.97 | 1.67 / 1.73 | 1.69 / 1.75 |
| Mixed · 8 | Fixed N=2 | 3/3 | 14.61 / 14.90 | 10.62 / 10.78 | 14.57 / 14.85 | 7.67 / 8.15 | 14.01 / 14.34 |
| Mixed · 8 | Fixed N=3 | 3/3 | 13.96 / 14.25 | 8.45 / 8.46 | 13.82 / 14.08 | 4.99 / 7.81 | 9.19 / 9.19 |
| Mixed · 8 | Adaptive v2 | 3/3 | 14.14 / 15.43 | 8.44 / 11.21 | 13.97 / 15.40 | 1.33 / 4.37 | 8.61 / 9.04 |

## Foreground and coordination

| Storm | Policy | Probe p95 ms | Probe p99 ms | Port retries | ≥100 ms count | ≥250 ms gaps | Unexpected SIGKILL | Critical batches |
|:---|:---|---:|---:|---:|---:|---:|---:|---:|
| Uniform · 6 | Unscheduled † | 22.39 / 24.64 * | 44.56 / 48.97 * | — | 2 | 1 | 0 | 2 |
| Uniform · 6 | Fixed N=2 | 4.08 / 4.40 | 9.92 / 10.55 | — | 0 | 0 | 0 | 0 |
| Uniform · 6 | Fixed N=3 | 7.85 / 7.88 | 13.29 / 23.41 | — | 7 | 2 | 0 | 0 |
| Uniform · 6 | Adaptive v2 | 7.81 / 7.96 | 15.92 / 18.18 | — | 7 | 0 | 0 | 0 |
| Uniform · 8 | Unscheduled † | 27.16 / 27.22 * | 57.68 / 62.69 * | — | 5 | 1 | 0 | 2 |
| Uniform · 8 | Fixed N=2 | 4.22 / 4.74 | 9.73 / 11.71 | — | 1 | 0 | 0 | 0 |
| Uniform · 8 | Fixed N=3 | 7.61 / 7.89 | 13.99 / 16.11 | — | 6 | 3 | 0 | 0 |
| Uniform · 8 | Adaptive v2 | 8.15 / 8.57 | 23.05 / 32.95 | — | 5 | 0 | 0 | 0 |
| Mixed · 8 | Unscheduled | 6.24 / 6.26 | 10.68 / 12.00 | 3.0 / 3.0 | 0 | 0 | 0 | 0 |
| Mixed · 8 | Fixed N=2 | 2.82 / 2.88 | 3.34 / 3.47 | 0.0 / 0.8 | 0 | 0 | 0 | 0 |
| Mixed · 8 | Fixed N=3 | 3.37 / 3.78 | 5.49 / 6.40 | 1.0 / 1.0 | 0 | 0 | 0 | 0 |
| Mixed · 8 | Adaptive v2 | 4.05 / 4.38 | 7.06 / 8.43 | 0.0 / 0.0 | 0 | 0 | 0 | 0 |

## Memory and paging

| Storm | Policy | Peak RSS GiB | Peak swap GiB | Peak rise GiB | Page-outs | Swap-out MiB |
|:---|:---|---:|---:|---:|---:|---:|
| Uniform · 6 | Unscheduled † | 4.91 / 6.02 * | 17.34 / 18.42 * | 3.53 / 3.70 * | 124 / 143 * | 4407.7 / 4857.3 * |
| Uniform · 6 | Fixed N=2 | 3.41 / 3.41 | 13.83 / 13.85 | 0.00 / 0.00 | 0 / 0 | 0.0 / 0.0 |
| Uniform · 6 | Fixed N=3 | 5.12 / 5.12 | 13.75 / 13.82 | 0.11 / 0.15 | 79 / 101 | 120.8 / 158.2 |
| Uniform · 6 | Adaptive v2 | 5.12 / 5.12 | 13.73 / 13.83 | 0.06 / 0.10 | 83 / 100 | 64.8 / 117.8 |
| Uniform · 8 | Unscheduled † | 3.75 / 4.51 * | 17.90 / 18.08 * | 3.13 / 3.19 * | 750 / 1141 * | 4138.6 / 4486.2 * |
| Uniform · 8 | Fixed N=2 | 3.41 / 3.41 | 13.67 / 13.81 | 0.00 / 0.00 | 23 / 109 | 0.0 / 0.0 |
| Uniform · 8 | Fixed N=3 | 5.12 / 5.12 | 13.82 / 13.86 | 0.20 / 1.33 | 84 / 182 | 200.4 / 1361.9 |
| Uniform · 8 | Adaptive v2 | 4.72 / 4.84 | 13.68 / 13.75 | 0.00 / 0.01 | 153 / 186 | 0.0 / 84.2 |
| Mixed · 8 | Unscheduled | 5.11 / 5.12 | 13.77 / 13.79 | 0.00 / 0.00 | 85 / 98 | 0.0 / 0.0 |
| Mixed · 8 | Fixed N=2 | 3.69 / 3.83 | 13.72 / 13.78 | 0.00 / 0.00 | 0 / 57 | 0.0 / 0.0 |
| Mixed · 8 | Fixed N=3 | 4.44 / 4.66 | 13.73 / 13.78 | 0.00 / 0.00 | 30 / 56 | 0.0 / 0.0 |
| Mixed · 8 | Adaptive v2 | 4.22 / 4.32 | 13.70 / 13.71 | 0.00 / 0.00 | 39 / 176 | 0.0 / 0.0 |

## Concurrency and checks

| Storm | Policy | Avg workers | Max workers | Avg cores | Last check s | Checks ≤1.5 s |
|:---|:---|---:|---:|---:|---:|---:|
| Uniform · 6 | Unscheduled † | — | — | — | — | — |
| Uniform · 6 | Fixed N=2 | 1.99 / 1.99 | 2 / 2 | 5.91 / 5.91 | — | — |
| Uniform · 6 | Fixed N=3 | 2.97 / 2.98 | 3 / 3 | 8.24 / 8.28 | — | — |
| Uniform · 6 | Adaptive v2 | 2.93 / 2.95 | 3 / 3 | 8.18 / 8.19 | — | — |
| Uniform · 8 | Unscheduled † | — | — | — | — | — |
| Uniform · 8 | Fixed N=2 | 1.99 / 1.99 | 2 / 2 | 5.89 / 5.90 | — | — |
| Uniform · 8 | Fixed N=3 | 2.71 / 2.71 | 3 / 3 | 7.58 / 7.60 | — | — |
| Uniform · 8 | Adaptive v2 | 2.64 / 2.65 | 3 / 3 | 7.13 / 7.19 | — | — |
| Mixed · 8 | Unscheduled | 4.50 / 4.51 | 8 / 8 | 6.75 / 6.76 | 1.69 / 1.76 | 0.0 / 0.0 |
| Mixed · 8 | Fixed N=2 | 1.95 / 1.96 | 2 / 2 | 3.67 / 3.70 | 14.40 / 14.57 | 1.0 / 2.6 |
| Mixed · 8 | Fixed N=3 | 2.26 / 2.27 | 3 / 3 | 4.15 / 4.27 | 9.21 / 9.22 | 1.0 / 1.8 |
| Mixed · 8 | Adaptive v2 | 2.29 / 2.31 | 4 / 4 | 4.15 / 4.16 | 8.82 / 9.08 | 2.0 / 2.0 |

## Matched rounds against N=2

Each difference is adaptive v2 minus fixed N=2 in the same round. Negative values favor adaptive. The last column requires a shorter makespan and lower foreground p95 and p99 together.

| Storm | Round | Wall Δ s | Probe p95 Δ ms | Probe p99 Δ ms | Check p99 Δ s | All three improved |
|:---|---:|---:|---:|---:|---:|:---|
| Uniform · 6 | 1 | -2.41 | +3.05 | +6.00 | — | No |
| Uniform · 6 | 2 | -2.26 | +3.91 | +5.82 | — | No |
| Uniform · 6 | 3 | -1.09 | +3.33 | +8.04 | — | No |
| Uniform · 8 | 1 | +9.50 | -1.70 | -4.94 | — | No |
| Uniform · 8 | 2 | -0.78 | +4.72 | +25.79 | — | No |
| Uniform · 8 | 3 | -1.38 | +3.94 | +13.32 | — | No |
| Mixed · 8 | 1 | -0.84 | +1.71 | +3.56 | -10.87 | No |
| Mixed · 8 | 2 | -0.43 | +0.99 | +2.80 | -5.40 | No |
| Mixed · 8 | 3 | +1.14 | +1.15 | +5.44 | -5.27 | No |

## Workload calibration

| Command | Solo time s | Solo peak MiB | Scored runtime range s | Scored peak range MiB |
|:---|---:|---:|---:|---:|
| zlib test | 5.41 | 1746 | 5.16–8.11 | 1739–1746 |
| TypeScript build | 5.68 | 1894 | 5.80–10.96 | 1415–2012 |
| TypeScript check + HTTP | 0.61 | 228 | 0.63–1.70 | 228–236 |

## Trial ledger

| Trial | Order | Outcome | Elapsed s | RSS GiB | Swap start → peak GiB | Page-outs | Probe p95 / p99 ms | Max probe ms | Retries |
|:---|:---|:---|---:|---:|---:|---:|---:|---:|---:|
| [1-6-parallel](../../heavy/results/1-6-parallel.csv) | — | Stopped | 13.90 | 3.53 | 12.25 → 15.99 | 100 | 25.21 / 39.06 | 305.3 | — |
| [1-8-parallel](../../heavy/results/1-8-parallel.csv) | — | Stopped | 18.27 | 4.70 | 14.61 → 17.66 | 260 | 27.24 / 51.42 | 444.6 | — |
| [2-8-parallel](../../heavy/results/2-8-parallel.csv) | — | Stopped | 20.37 | 2.80 | 14.92 → 18.13 | 1239 | 27.07 / 63.95 | 188.8 | — |
| [2-6-parallel](../../heavy/results/2-6-parallel.csv) | — | Stopped | 19.44 | 6.30 | 15.37 → 18.68 | 148 | 19.58 / 50.07 | 146.0 | — |
| [1-u8-adaptive](1-u8-adaptive.csv) | — | Complete | 34.08 | 3.23 | 12.00 → 12.00 | 153 | 3.17 / 7.27 | 60.8 | — |
| [1-u8-fixed2](1-u8-fixed2.csv) | — | Complete | 24.58 | 3.41 | 11.99 → 11.99 | 131 | 4.87 / 12.21 | 123.1 | — |
| [1-u8-fixed3](1-u8-fixed3.csv) | — | Complete | 21.82 | 4.65 | 11.98 → 13.59 | 207 | 7.96 / 16.64 | 240.2 | — |
| [1-u6-fixed3](1-u6-fixed3.csv) | — | Complete | 14.84 | 5.12 | 13.59 → 13.75 | 106 | 7.89 / 12.78 | 363.0 | — |
| [1-u6-adaptive](1-u6-adaptive.csv) | — | Complete | 15.00 | 5.12 | 13.75 → 13.86 | 104 | 6.85 / 15.92 | 203.1 | — |
| [1-u6-fixed2](1-u6-fixed2.csv) | — | Complete | 17.41 | 3.41 | 13.85 → 13.85 | 0 | 3.80 / 9.92 | 15.2 | — |
| [1-mix-parallel](1-mix-parallel.csv) | HHLHLLHL | Complete | 10.39 | 5.12 | 13.77 → 13.77 | 101 | 5.33 / 9.00 | 11.7 | 3 |
| [1-mix-fixed3](1-mix-fixed3.csv) | HHLHLLHL | Complete | 14.32 | 4.42 | 13.73 → 13.73 | 4 | 3.37 / 5.49 | 7.3 | 1 |
| [1-mix-fixed2](1-mix-fixed2.csv) | HHLHLLHL | Complete | 14.97 | 3.87 | 13.72 → 13.72 | 0 | 2.76 / 3.51 | 6.3 | 0 |
| [1-mix-adaptive](1-mix-adaptive.csv) | HHLHLLHL | Complete | 14.14 | 4.22 | 13.71 → 13.71 | 39 | 4.47 / 7.06 | 22.1 | 0 |
| [2-mix-fixed2](2-mix-fixed2.csv) | LLHLHHHL | Complete | 14.45 | 3.64 | 13.70 → 13.70 | 0 | 2.82 / 3.15 | 6.4 | 1 |
| [2-mix-adaptive](2-mix-adaptive.csv) | LLHLHHHL | Complete | 14.02 | 4.34 | 13.70 → 13.70 | 37 | 3.81 / 5.95 | 8.8 | 0 |
| [2-mix-fixed3](2-mix-fixed3.csv) | LLHLHHHL | Complete | 13.51 | 4.72 | 13.70 → 13.70 | 63 | 3.29 / 4.31 | 6.7 | 1 |
| [2-mix-parallel](2-mix-parallel.csv) | LLHLHHHL | Complete | 10.09 | 5.11 | 13.68 → 13.68 | 46 | 6.24 / 10.68 | 22.4 | 3 |
| [2-u6-adaptive](2-u6-adaptive.csv) | — | Complete | 15.10 | 5.12 | 13.66 → 13.73 | 36 | 7.99 / 15.64 | 133.8 | — |
| [2-u6-fixed3](2-u6-fixed3.csv) | — | Complete | 14.90 | 5.12 | 13.73 → 13.84 | 79 | 7.17 / 13.29 | 196.1 | — |
| [2-u6-fixed2](2-u6-fixed2.csv) | — | Complete | 17.36 | 3.41 | 13.83 → 13.83 | 0 | 4.08 / 9.82 | 30.4 | — |
| [2-u8-fixed3](2-u8-fixed3.csv) | — | Complete | 20.80 | 5.12 | 13.82 → 13.82 | 84 | 6.69 / 12.35 | 352.5 | — |
| [2-u8-adaptive](2-u8-adaptive.csv) | — | Complete | 22.38 | 4.72 | 13.75 → 13.77 | 194 | 8.67 / 35.42 | 138.2 | — |
| [2-u8-fixed2](2-u8-fixed2.csv) | — | Complete | 23.17 | 3.41 | 13.67 → 13.67 | 23 | 3.96 / 9.63 | 17.4 | — |
| [3-u6-adaptive](3-u6-adaptive.csv) | — | Complete | 16.22 | 4.43 | 13.66 → 13.70 | 83 | 7.81 / 18.75 | 217.5 | — |
| [3-u6-fixed3](3-u6-fixed3.csv) | — | Complete | 15.81 | 5.01 | 13.70 → 13.70 | 27 | 7.85 / 25.94 | 241.4 | — |
| [3-u6-fixed2](3-u6-fixed2.csv) | — | Complete | 17.31 | 3.41 | 13.68 → 13.68 | 0 | 4.48 / 10.70 | 15.3 | — |
| [3-u8-adaptive](3-u8-adaptive.csv) | — | Complete | 21.88 | 4.87 | 13.68 → 13.68 | 65 | 8.15 / 23.05 | 216.6 | — |
| [3-u8-fixed3](3-u8-fixed3.csv) | — | Complete | 20.77 | 5.12 | 13.68 → 13.87 | 53 | 7.61 / 13.99 | 155.7 | — |
| [3-u8-fixed2](3-u8-fixed2.csv) | — | Complete | 23.26 | 3.41 | 13.85 → 13.85 | 0 | 4.22 / 9.73 | 13.8 | — |
| [3-mix-fixed2](3-mix-fixed2.csv) | LHHLHLHL | Complete | 14.61 | 3.69 | 13.79 → 13.79 | 71 | 2.90 / 3.34 | 5.2 | 0 |
| [3-mix-fixed3](3-mix-fixed3.csv) | LHHLHLHL | Complete | 13.96 | 4.44 | 13.79 → 13.79 | 30 | 3.88 / 6.63 | 12.5 | 0 |
| [3-mix-parallel](3-mix-parallel.csv) | LHHLHLHL | Complete | 11.12 | 4.87 | 13.79 → 13.79 | 85 | 6.26 / 12.33 | 34.5 | 3 |
| [3-mix-adaptive](3-mix-adaptive.csv) | LHHLHLHL | Complete | 15.76 | 3.47 | 13.66 → 13.66 | 210 | 4.05 / 8.78 | 15.0 | 0 |

## Interruptions

- 1-6-parallel stopped after 13.90 s for critical memory pressure. 0/6 commands finished. Peak rise was 3.75 GiB.
- 1-8-parallel stopped after 18.27 s for critical memory pressure. 0/8 commands finished. Peak rise was 3.05 GiB.
- 2-8-parallel stopped after 20.37 s for critical memory pressure. 0/8 commands finished. Peak rise was 3.21 GiB.
- 2-6-parallel stopped after 19.44 s for critical memory pressure. 0/6 commands finished. Peak rise was 3.31 GiB.

## Scope

Trial order H and L indicates heavy and light submissions. A stopped time measures time to intervention. Aggregate RSS is sampled. Page-outs and swap-outs are distinct system counters. Swap-out MiB is logical volume. Swap rise is measured against the start of each window. Swap may turn over even if the peak is flat. Available memory and prior evictions varied across trials. A watchdog kill is excluded from unexpected SIGKILL counts. Port retries apply only to the mixed storm. See the [methodology](../README.md) and [machine-readable results](stats.json).
