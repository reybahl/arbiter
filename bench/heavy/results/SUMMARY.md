# Heavy workload measurements

Apple M3 Pro, 11 cores, 18 GiB, macOS-26.6.2-arm64-arm-64bit. 22 measured batches. An isolated three-thread worker ran for 5.47 s and peaked at 1.705 GiB. The separate training run is excluded from scored results.

Entries give **median / p90 across completed batches** unless marked as counts. Within-batch job and foreground percentiles are computed first. Quantiles use linear interpolation. Three trials give limited tail precision.

![Heavy batch results](comparison.svg)

## Time and responsiveness

| Agents | Policy | Makespan s | Probe p95 ms | Probe p99 ms | Job p50 s | Job p99 s |
|---:|:---|---:|---:|---:|---:|---:|
| 6 | Fixed N=2 | 18.60 / 18.68 | 4.87 / 5.74 | 10.73 / 11.03 | 12.25 / 12.76 | 18.59 / 18.68 |
| 6 | Adaptive | 31.71 / 33.70 | 3.09 / 3.40 | 5.18 / 8.89 | 18.26 / 20.44 | 31.44 / 33.44 |
| 6 | Adaptive + STOP | 27.63 / 30.86 | 2.76 / 2.86 | 4.85 / 6.32 | 14.21 / 17.67 | 27.35 / 30.59 |
| 8 | Fixed N=2 | 23.99 / 24.42 | 5.26 / 5.41 | 10.47 / 10.87 | 14.65 / 14.98 | 23.98 / 24.41 |
| 8 | Adaptive | 38.02 / 40.80 | 2.63 / 3.61 | 3.83 / 7.97 | 19.46 / 22.55 | 37.65 / 40.43 |
| 8 | Adaptive + STOP | 38.56 / 40.96 | 2.79 / 2.96 | 4.23 / 8.04 | 19.48 / 22.65 | 38.17 / 40.59 |

## Memory and paging

| Agents | Policy | Peak RSS GiB | Peak swap GiB | Peak rise GiB | Swap-out MiB | Page-out MiB |
|---:|:---|---:|---:|---:|---:|---:|
| 6 | Fixed N=2 | 3.41 / 3.41 | 14.25 / 16.95 | 0.00 / 0.56 | 17.9 / 578.1 | 0.4 / 2.4 |
| 6 | Adaptive | 1.71 / 3.08 | 14.73 / 15.30 | 0.00 / 0.00 | 240.8 / 393.5 | 3.5 / 7.4 |
| 6 | Adaptive + STOP | 3.42 / 3.42 | 15.31 / 15.70 | 0.00 / 0.00 | 0.0 / 47.2 | 1.8 / 2.9 |
| 8 | Fixed N=2 | 3.41 / 3.41 | 16.20 / 16.48 | 0.00 / 0.00 | 214.4 / 369.1 | 0.1 / 2.5 |
| 8 | Adaptive | 3.42 / 3.42 | 15.36 / 15.61 | 0.00 / 0.00 | 0.0 / 315.6 | 1.2 / 8.8 |
| 8 | Adaptive + STOP | 3.42 / 3.42 | 15.74 / 15.88 | 0.00 / 0.00 | 0.0 / 0.0 | 0.0 / 0.3 |

## Host VM counters in pages

| Agents | Policy | Page-ins | Page-outs | Swap-ins | Swap-outs |
|---:|:---|---:|---:|---:|---:|
| 6 | Fixed N=2 | 6401 / 10960 | 24 / 152 | 4605 / 24826 | 1147 / 36997 |
| 6 | Adaptive | 13980 / 51228 | 223 / 476 | 34587 / 52666 | 15409 / 25183 |
| 6 | Adaptive + STOP | 26606 / 35508 | 113 / 185 | 24373 / 25124 | 0 / 3018 |
| 8 | Fixed N=2 | 13683 / 53776 | 7 / 159 | 39467 / 52877 | 13724 / 23624 |
| 8 | Adaptive | 22578 / 32363 | 79 / 566 | 19758 / 44991 | 0 / 20197 |
| 8 | Adaptive + STOP | 4808 / 15830 | 1 / 16 | 13081 / 22638 | 0 / 0 |

## Worker behavior

| Agents | Policy | Worker p50 s | Peak per worker p50 GiB | Max overlap | Avg workers | Avg cores | Longest probe ms |
|---:|:---|---:|---:|---:|---:|---:|---:|
| 6 | Fixed N=2 | 6.22 / 6.34 | 1.71 / 1.71 | 2 / 2 | 1.99 / 1.99 | 5.78 / 5.78 | 86.8 / 98.7 |
| 6 | Adaptive | 5.28 / 5.52 | 1.71 / 1.71 | 1 / 2 | 0.99 / 1.18 | 2.94 / 3.46 | 10.6 / 46.3 |
| 6 | Adaptive + STOP | 5.18 / 5.33 | 1.71 / 1.71 | 2 / 2 | 1.21 / 1.22 | 3.55 / 3.60 | 33.4 / 72.8 |
| 8 | Fixed N=2 | 5.85 / 5.91 | 1.71 / 1.71 | 2 / 2 | 1.99 / 1.99 | 5.84 / 5.86 | 61.5 / 70.2 |
| 8 | Adaptive | 5.35 / 5.71 | 1.71 / 1.71 | 2 / 2 | 1.15 / 1.51 | 3.40 / 4.47 | 17.9 / 49.3 |
| 8 | Adaptive + STOP | 5.43 / 5.64 | 1.71 / 1.71 | 2 / 2 | 1.15 / 1.75 | 3.39 / 5.21 | 18.6 / 20.0 |

## Interrupted windows only

Median / p90 through cancellation and cleanup. Elapsed time is time to the guard decision. These samples are excluded from all completed-batch tables.

| Agents | Policy | Windows | Elapsed s | Peak swap GiB | Rise GiB | Swap-out MiB | Page-outs | p95 ms | p99 ms |
|---:|:---|---:|---:|---:|---:|---:|---:|---:|---:|
| 6 | Unscheduled | 2 | 16.67 / 18.89 | 17.34 / 18.42 | 3.53 / 3.70 | 4407.7 / 4857.3 | 124 / 143 | 22.39 / 24.64 | 44.56 / 48.97 |
| 8 | Unscheduled | 2 | 19.32 / 20.16 | 17.90 / 18.08 | 3.13 / 3.19 | 4138.6 / 4486.2 | 750 / 1141 | 27.16 / 27.22 | 57.68 / 62.69 |

## Events across all trials

| Agents | Policy | Finished batches | Probes ≥100 ms | Gaps ≥250 ms | Unexpected SIGKILL | STOPs | Guard trips |
|---:|:---|---:|---:|---:|---:|---:|---:|
| 6 | Unscheduled | 0/2 | 2 | 1 | 0 | 0 | 2 |
| 6 | Fixed N=2 | 3/3 | 1 | 0 | 0 | 0 | 0 |
| 6 | Adaptive | 3/3 | 0 | 0 | 0 | 0 | 0 |
| 6 | Adaptive + STOP | 3/3 | 0 | 0 | 0 | 2 | 0 |
| 8 | Unscheduled | 0/2 | 5 | 1 | 0 | 0 | 2 |
| 8 | Fixed N=2 | 3/3 | 0 | 0 | 0 | 0 | 0 |
| 8 | Adaptive | 3/3 | 0 | 0 | 0 | 0 | 0 |
| 8 | Adaptive + STOP | 3/3 | 0 | 0 | 0 | 0 | 0 |

## Individual trials in execution order

| Run | Wall s | Peak RSS GiB | Swap start → peak GiB | Swap-out MiB | Page-outs | p95 / p99 ms | Overlap | STOPs |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|
| [1-6-adaptive](1-6-adaptive.csv) | 34.20 | 1.71 | 11.61 → 11.61 | 0.0 | 539 | 3.48 / 9.81 | 1 | 0 |
| [1-6-fixed2](1-6-fixed2.csv) | 18.71 | 3.41 | 11.54 → 12.25 | 718.1 | 184 | 4.87 / 10.73 | 2 | 0 |
| [1-6-parallel](1-6-parallel.csv) | Stopped at 13.90 | 3.53 | 12.25 → 15.99 | 3845.6 | 100 | 25.21 / 39.06 | — | 0 |
| [1-6-preempt](1-6-preempt.csv) | 26.98 | 3.42 | 15.31 → 15.31 | 0.0 | 113 | 2.89 / 6.69 | 2 | 0 |
| [1-8-parallel](1-8-parallel.csv) | Stopped at 18.27 | 4.70 | 14.61 → 17.66 | 3704.1 | 260 | 27.24 / 51.42 | — | 0 |
| [1-8-fixed2](1-8-fixed2.csv) | 23.55 | 3.41 | 16.55 → 16.55 | 214.4 | 7 | 5.26 / 10.47 | 2 | 0 |
| [1-8-preempt](1-8-preempt.csv) | 23.99 | 3.42 | 15.91 → 15.91 | 0.0 | 1 | 3.01 / 8.99 | 2 | 0 |
| [1-8-adaptive](1-8-adaptive.csv) | 28.45 | 3.42 | 15.68 → 15.68 | 0.0 | 688 | 3.85 / 9.00 | 2 | 0 |
| [2-8-adaptive](2-8-adaptive.csv) | 38.02 | 3.42 | 15.36 → 15.36 | 394.5 | 79 | 2.63 / 3.83 | 2 | 0 |
| [2-8-parallel](2-8-parallel.csv) | Stopped at 20.37 | 2.80 | 14.92 → 18.13 | 4573.1 | 1239 | 27.07 / 63.95 | — | 0 |
| [2-8-fixed2](2-8-fixed2.csv) | 23.99 | 3.41 | 16.20 → 16.20 | 407.8 | 0 | 5.45 / 10.12 | 2 | 0 |
| [2-8-preempt](2-8-preempt.csv) | 38.56 | 3.42 | 15.74 → 15.74 | 0.0 | 20 | 2.79 / 4.23 | 2 | 0 |
| [2-6-parallel](2-6-parallel.csv) | Stopped at 19.44 | 6.30 | 15.37 → 18.68 | 4969.8 | 148 | 19.58 / 50.07 | — | 0 |
| [2-6-fixed2](2-6-fixed2.csv) | 18.60 | 3.41 | 17.62 → 17.62 | 17.9 | 0 | 5.95 / 11.11 | 2 | 0 |
| [2-6-preempt](2-6-preempt.csv) | 27.63 | 3.42 | 15.80 → 15.80 | 59.0 | 0 | 2.76 / 4.85 | 2 | 2 |
| [2-6-adaptive](2-6-adaptive.csv) | 27.42 | 3.42 | 15.44 → 15.44 | 240.8 | 125 | 3.09 / 5.18 | 2 | 0 |
| [3-6-preempt](3-6-preempt.csv) | 31.67 | 1.71 | 15.13 → 15.13 | 0.0 | 203 | 2.26 / 3.76 | 1 | 0 |
| [3-6-adaptive](3-6-adaptive.csv) | 31.71 | 1.71 | 14.73 → 14.73 | 431.7 | 223 | 1.82 / 2.78 | 1 | 0 |
| [3-6-fixed2](3-6-fixed2.csv) | 18.01 | 3.41 | 14.25 → 14.25 | 0.0 | 24 | 4.74 / 8.99 | 2 | 0 |
| [3-8-fixed2](3-8-fixed2.csv) | 24.53 | 3.41 | 14.15 → 14.15 | 0.0 | 197 | 3.88 / 10.96 | 2 | 0 |
| [3-8-preempt](3-8-preempt.csv) | 41.56 | 1.72 | 13.48 → 13.48 | 0.0 | 0 | 1.68 / 2.67 | 1 | 0 |
| [3-8-adaptive](3-8-adaptive.csv) | 41.49 | 1.72 | 13.33 → 13.33 | 0.0 | 1 | 1.56 / 1.93 | 1 | 0 |

### Watchdog interventions

- **1-6-parallel** stopped for critical memory pressure. 0 of 6 commands finished. The guard cancelled 6. The longest foreground probe took 305.3 ms.
- **1-8-parallel** stopped for critical memory pressure. 0 of 8 commands finished. The guard cancelled 8. The longest foreground probe took 444.6 ms.
- **2-8-parallel** stopped for critical memory pressure. 0 of 8 commands finished. The guard cancelled 8. The longest foreground probe took 188.8 ms.
- **2-6-parallel** stopped for critical memory pressure. 0 of 6 commands finished. The guard cancelled 6. The longest foreground probe took 146.0 ms.

## Measurement checks

126 verified round trips across 25,051 probes. Observed worker RSS ranged from 1.70 to 1.71 GiB. Actual worker durations ranged from 5.14 to 6.99 s. 0 exceeded 20 s. 0 peaked below 1.5 GiB under contention.

Each VM page is 16 KiB. Swap-out MiB is the reported page count times page size, a logical volume that can differ from physical SSD writes. Peak rise is relative to each batch start. Peak RSS sums sampled workload processes. Job latency includes queueing. Average workers and cores are total worker duration and CPU time respectively divided by makespan. An unexpected SIGKILL would be a possible OOM event. No process signal by itself establishes the cause. See the [methodology](../README.md) for guard thresholds and limitations.

## Coverage

Planned 3 attempts per policy and size. The guard stops further attempts in a cell after two interventions. Initial swap in the measured windows ranged from 11.54 to 17.62 GiB. A completed run with zero peak increase can still record swap-out activity if other pages were released.
