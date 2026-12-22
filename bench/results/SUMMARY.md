# Local benchmark

Apple M3 Pro, 11 cores, 18 GiB, macOS-26.6.2-arm64-arm-64bit. 7 trials per cell. Each entry gives **median / p90 across trials**. Job and probe percentiles are computed within each trial first. All percentiles use linear interpolation.

![Workstation benchmark](comparison.svg)

## Completion and interaction

| Agents | Policy | Wall s | Job p50 ms | Job p99 ms | Probe p50 ms | Probe p95 ms | Probe p99 ms |
|---:|:---|---:|---:|---:|---:|---:|---:|
| 6 | Unscheduled | 1.38 / 1.40 | 190 / 201 | 1060 / 1089 | 2.43 / 2.83 | 5.61 / 9.68 | 12.24 / 21.51 |
| 6 | Fixed N=2 | 2.38 / 2.42 | 174 / 176 | 1997 / 2013 | 1.56 / 1.60 | 2.95 / 3.16 | 3.43 / 3.86 |
| 6 | Adaptive | 1.68 / 1.71 | 214 / 345 | 1273 / 1321 | 1.91 / 1.95 | 4.22 / 4.68 | 6.20 / 8.58 |
| 6 | Adaptive + STOP | 1.78 / 1.85 | 295 / 324 | 1378 / 1434 | 1.65 / 1.81 | 4.04 / 4.81 | 5.41 / 6.36 |
| 8 | Unscheduled | 1.68 / 1.71 | 207 / 219 | 1368 / 1387 | 3.19 / 3.31 | 7.68 / 9.15 | 12.18 / 16.35 |
| 8 | Fixed N=2 | 2.94 / 3.19 | 174 / 175 | 2610 / 2703 | 1.58 / 1.62 | 2.91 / 3.12 | 3.47 / 3.83 |
| 8 | Adaptive | 1.88 / 2.18 | 487 / 610 | 1480 / 1757 | 2.12 / 2.31 | 4.31 / 5.05 | 5.94 / 8.04 |
| 8 | Adaptive + STOP | 2.32 / 2.42 | 427 / 564 | 1869 / 1955 | 1.75 / 2.23 | 3.99 / 4.42 | 4.90 / 5.92 |

## Memory and coordination

| Agents | Policy | Peak RSS MiB | Peak swap MiB | Swap rise MiB | Bind retries | Pauses |
|---:|:---|---:|---:|---:|---:|---:|
| 6 | Unscheduled | 866 / 912 | 10723.5 / 10723.5 | 0.0 / 0.0 | 4.0 / 4.0 | 0.0 / 0.0 |
| 6 | Fixed N=2 | 400 / 421 | 10723.5 / 10723.5 | 0.0 / 0.0 | 1.0 / 2.0 | 0.0 / 0.0 |
| 6 | Adaptive | 571 / 588 | 10723.5 / 10723.5 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| 6 | Adaptive + STOP | 582 / 589 | 10723.5 / 10723.5 | 0.0 / 0.0 | 0.0 / 0.0 | 2.0 / 2.0 |
| 8 | Unscheduled | 1153 / 1212 | 10723.5 / 10723.5 | 0.0 / 0.0 | 6.0 / 6.0 | 0.0 / 0.0 |
| 8 | Fixed N=2 | 407 / 423 | 10723.5 / 10723.5 | 0.0 / 0.0 | 2.0 / 3.0 | 0.0 / 0.0 |
| 8 | Adaptive | 580 / 595 | 10723.5 / 10723.5 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 / 0.0 |
| 8 | Adaptive + STOP | 577 / 586 | 10723.5 / 10723.5 | 0.0 / 0.0 | 0.0 / 0.0 | 3.0 / 3.0 |

## System counters in 16 KiB pages

| Agents | Policy | Page-ins | Page-outs | Swap-ins | Swap-outs |
|---:|:---|---:|---:|---:|---:|
| 6 | Unscheduled | 6922 / 9231 | 26 / 74 | 0.0 / 1.6 | 0.0 / 0.0 |
| 6 | Fixed N=2 | 6775 / 6940 | 0 / 4 | 8.0 / 439.4 | 0.0 / 0.0 |
| 6 | Adaptive | 6751 / 7000 | 0 / 14 | 0.0 / 5.6 | 0.0 / 0.0 |
| 6 | Adaptive + STOP | 6770 / 6987 | 0 / 27 | 0.0 / 4.0 | 0.0 / 0.0 |
| 8 | Unscheduled | 9103 / 9292 | 2 / 33 | 0.0 / 10.4 | 0.0 / 0.0 |
| 8 | Fixed N=2 | 8966 / 12634 | 0 / 9 | 0.0 / 8.8 | 0.0 / 0.0 |
| 8 | Adaptive | 8963 / 9056 | 0 / 5 | 0.0 / 0.0 | 0.0 / 0.0 |
| 8 | Adaptive + STOP | 8980 / 9045 | 0 / 0 | 0.0 / 5.2 | 0.0 / 0.0 |

## Uncontended overhead

Across 101 alternating pairs of process launches, direct `/usr/bin/true` took 1.66 / 2.28 ms, wrapped took 3.76 / 4.62 ms and **paired added time was 2.09 / 2.65 ms**. One cold wrapped invocation including daemon startup took 5.58 ms total. Warm connect, ping and disconnect cost 16.29 / 16.60 µs per RPC across seven batches of 500.

## Scope

1176 completed commands, 32 pauses, 0 swap-out pages across measured windows. Starting swap ranged from 10707.5 to 10723.5 MiB. Page and swap counters include unrelated activity. RSS sums the sampled workload descendants and can count shared pages more than once. See the [methodology](../../README.md) for limits and reproduction.

## Cold-start check

A separate 31-pair check used a fresh daemon directory for each pair and a 120 ms gap between pairs. Direct launches took 4.80 / 9.13 ms, wrapped launches took 13.49 / 19.08 ms, and paired added time was **5.60 / 14.35 ms**. The cold test includes directory creation and daemon startup. Its cadence and machine state differ from the warm test.
