# Delta-reservation experiment

[Verified report](results/SUMMARY.md) · [Chart](results/comparison.svg) · [Trial log](results/runs.jsonl) · [Trial plan](results/plan.json)

## Results

All nine v2 trials finished without critical pressure. No matched trial improved makespan and both foreground percentiles together over N=2. N=3 had the lowest median makespan among scheduled modes in every scenario. N=2 gave the best median foreground p99 in all three. These results do not establish a general advantage over a fixed concurrency limit.

V2 did help the TypeScript checks. Their median p50 dropped from 7.67 s with N=2 to 1.33 s, and their p99 dropped from 14.01 s to 8.61 s. The mixed median makespan improved by 3.3%, but the trial p90 was worse (15.43 vs 14.90 s). Foreground p99 more than doubled (7.06 vs 3.34 ms). The mixed unrestricted baseline finished fastest at 10.39 s and incurred nine bind retries. N=2 had one, N=3 had two and v2 had zero. These are totals across three repetitions.

Under uniform load v2 cut median makespan by 13% at six jobs and 4% at eight versus N=2. The eight-job v2 makespan ranged from 21.88 to 34.08 s. Across the six uniform trials v2 recorded 12 foreground stalls of at least 100 ms and N=2 recorded one. The four historical unscheduled safety stops establish a risk of critical pressure but leave their makespans unknown.

[Scheduler and test diff against v1](scheduler.patch)

## What changed

The daemon reads each active job's process-tree RSS before taking the host memory snapshot at scheduling events. The starting prediction is the command profile's peak RSS. The effective peak also covers the largest sampled footprint seen in this execution. For a known, established job the charge in MiB is

```
64 + ceil(max(0, effective_peak_bytes - live_resident_bytes) / 1048576)
```

A new admission pays the entire prediction plus the pad. That lasts through PID registration and the first 250 ms afterward. A missing sample also pays the full amount. This keeps one burst of admissions from using memory that another job has yet to allocate. The 64 MiB pad replaces the earlier 40% peak uplift plus 64 MiB. The experiment measures that combined accounting change. It cannot separate the effect of each component.

First-seen heavy, medium and light commands start at 2,048, 512 and 192 MiB. After an observed plateau within 8 MiB for 500 ms, an unknown command can reduce its prediction to 1.25 times its observed peak, with a floor at half its initial estimate. Renewed growth outside the band restores the full prior. A command can allocate much later than the plateau. This remains a best-effort prediction.

The host reserve, CPU budget, pressure thresholds, bounded bypass and aging rules remain unchanged. No preemption flag is used in the v2 run. New samples come from socket events and the existing timeouts for blocked admission. The RSS walk is limited to 12 levels and 128 children per node. It can double-count shared pages, miss short-lived children or understate memory demand when a process is compressed. The kernel's available-memory estimate is also approximate.

## Workloads

**Uniform.** The original three-thread zlib regression worker still uses 232 MiB per shard and level 4. Each command generates, compresses, checks corruption handling, restores and compares 22.8 million records. The historical unrestricted windows come from [the previous experiment](../heavy/results/SUMMARY.md). All four hit the safety guard. No unrestricted uniform batch was launched again.

**Mixed.** Four builds each compile 690 generated TypeScript modules containing 34,500 typed mapping functions. Four checks each type-check 22 modules containing 1,100 functions without emitting. These are real Compiler API invocations using the installed TypeScript package, strict mode and ES2020. Generated inputs and emitted JavaScript reside in memory. Each build verifies the output count. This isolates compiler work from disk and network variability. It does not represent an incremental production monorepo build.

Each check binds loopback TCP, validates an HTTP response, then retains the server until the check finishes. Unscheduled and fixed controls try 3000 and fall back to an ephemeral port on EADDRINUSE. Adaptive jobs use their PORT leases and the same fallback. No sleep is used to force collisions. Port retry savings come from leasing and could also be implemented independently of the scheduler.

All agents are ready at time zero. The fixed controls use a FIFO pending queue and replenish it at the meter cadence, roughly 20 ms plus measurement cost. Unrestricted and adaptive modes launch commands back-to-back. Adaptive admission can reorder requests under the existing fit and fairness rules. No rule prioritizing checks was added.

## Experimental controls

Three rounds use seeded random policy and scenario order (212). A separate seeded shuffle (662) matches mixed submission order across policies within each round. The mixed order is HH LH LL HL in round one, LL HL HH HL in round two and LH HL HL HL in round three, with H for build and L for check. Actual process startup order can differ. The machine-readable plan is authoritative.

A single unscored execution of each job type trains the profiles. Every adaptive trial gets a new private daemon with the same three initial rows. Learning continues within a batch. File and VM caches are left intact. Initial host pressure varies between batches. The previous uniform results are historical context, not a randomized v1 versus v2 experiment. Saved host snapshots omit wall-clock timestamps and free-disk figures; runtime disk safeguards remain active.

The [heavy harness](../heavy/run.py) retains the previous pressure, disk, swap, stall, unexpected-exit and 145-second batch safeguards. The TypeScript driver adds a 75-second launch timeout, including queue time, for those commands. Starting a batch requires at least 13 GiB of disk headroom and pressure below critical. The watchdog cancels benchmark workers after 750 ms of sustained critical pressure, more than 9 GiB swap growth, a probe over 750 ms, or disk headroom under 10 GiB. After a critical cancellation it waits 20 seconds and checks pressure. Two interventions in one cell suppress another attempt. The test can still cause system-wide pauses and paging.

## Reading the numbers

- The cumulative host VM readings, command status and foreground probe timings are saved for every window. RSS sums sampled processes in the workload tree, excluding the driver, background daemon, meter and probe. Peak per-command RSS uses the command's own kernel high-water mark. Memory footprints vary with concurrency and garbage collection.
- Job latency begins at batch release, including any semaphore or daemon delay. Worker durations cover execution only. The foreground proxy launches and waits for `/usr/bin/true` at normal priority. A probe of at least 100 ms counts as a stall. Meter gaps of at least 250 ms are tracked separately. The two can overlap.
- The report first calculates job p50/p99 by class and probe p95/p99 inside each trial. It then reports median and interpolated p90 across trials. The samples are small. Retry entries count checks that had to rebind within a batch. Uniform workers never bind a port.
- A guard cancellation has no completed makespan. Interrupted windows get their own observed metrics and count toward the completion denominator. Historical windows are marked. A first-run spike is distinct from a median across both windows.
- Elapsed time, latency, counter deltas, traces and output fingerprints are checked by `report_delta.py`. VM counters include unrelated applications. Page-outs and swap-outs are separate events. Peak swap rise is the maximum observed usage minus the initial sample, so zero growth is possible alongside positive swap-out traffic.

## Reproduction

On macOS with Command Line Tools, Python 3.10+, Node and a standard TypeScript package with `tsc` on PATH, run `make test` then `make delta`. New results are saved in a timestamped directory. The historical traces ship with this project. `python3 bench/v2/report_delta.py` rebuilds the included tables and chart without launching jobs. To resume an interrupted test at the same project location and configuration, pass `--out PATH --resume` to `bench/v2/run_delta.py`.
