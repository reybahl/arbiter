# Memory-intensive workload benchmark

[Measured results and individual trials](results/SUMMARY.md) · [Chart](results/comparison.svg) · [Raw job log](results/runs.jsonl)

## Results

Fixed N=2 completed all six batches and had a shorter makespan in every comparison with adaptive. Relative to fixed, adaptive took 70% longer with six jobs and 58% longer with eight. It cut median foreground p99 by 52% and 63% respectively. These measurements show a tradeoff between interactive latency and total completion time.

Every unscheduled batch reached sustained critical pressure before a worker finished. These four safety stops leave unrestricted completion time unknown. Among 25,051 probes, seven launches reached 100 ms during unscheduled windows, one during fixed and none with either adaptive policy. All 126 scheduled commands finished. No unexplained worker SIGKILL or allocation failure was observed.

The trained profile reserved roughly 2.45 GiB for each worker. With headroom changing and active reservations counted against current available memory, adaptive often ran a single worker. The eight-job median was 1.15 active workers compared with 1.99 for fixed. Preemption issued only two stops in one of six enabled trials, too few to demonstrate a reliable benefit. There was no consistent paging winner between fixed and adaptive. The heavier workload establishes a case for limiting concurrency, while a static two-slot limit remained the fastest tested policy that completed safely.

## Reproduce

Run `make heavy` on macOS with Xcode Command Line Tools and Python 3.10+. Only the benchmark worker links the system zlib. Budget several minutes and expect substantial system-wide paging, possible pauses and elevated swap usage afterward. The test deliberately requests more than a busy workstation can keep resident. Avoid running it during important interactive work.

The [small mixed-workload benchmark](../results/SUMMARY.md) remains separate. This benchmark exercises the same scheduler and thresholds with memory-intensive parallel jobs; port and lock tests are covered by the small suite.

## Work per command

Each three-thread C regression test generates three 232 MiB log shards. Each 32-byte event contains a timestamp, client, latency, payload size, route, status, data center, method, tenant and sequence number. All 22,806,528 events per command are processed. Each thread compresses its shard with zlib at level 4. The test corrupts a trailer and requires the decoder to reject it, restores the stream, decompresses it again, compares every byte and verifies CRC equality. Each command gets a reproducible independent seed. The driver checks that compressed lengths match for the same seed across policies.

Inputs, compressed streams and decoded buffers coexist through verification. There are no sleeps, idle memory pads or disk-backed fixtures inside the job. The peak occurs late in the test. A job interrupted earlier may never reach its calibrated peak. Estimating six or eight simultaneous peaks by multiplication gives potential demand, not observed aggregate RSS.

The separate calibration must measure 1.5–3 GiB and 5–20 seconds before scoring starts. Measurements under contention can fall outside those ranges. The workload is a focused compression test on synthetic data and does not model mixed build dependencies, installations or compiler cache reuse.

## Policies

1. Unscheduled launches all commands back-to-back.
2. Fixed N=2 admits up to two commands and launches another as soon as the driver observes an exit. Detection is at the sampling cadence, so it can add roughly one sample interval at a handoff.
3. Adaptive sends all commands through `arbiter run --class=heavy` with separate agent IDs. Each trial has a fresh daemon and the same single-command training profile. The working directory and argv are constant. The seed changes only in the environment. The controller can continue learning from completions within a trial.
4. Adaptive + STOP additionally enables `--preempt` on every command with streams redirected. Under the existing policy there must be at least two active jobs and either high CPU utilization, elevated memory pressure or swap-out activity. A zero STOP count means preemption never activated.

The three rounds alternate which size runs first. Policy order is shuffled within size with seed 401. There is a three-second gap before each trial. The harness does not purge caches, clear swap, alter kernel settings or evict apps explicitly. Prior batches and unrelated processes change headroom. Treat measurements as observations of this workstation session. A high starting swap level can coexist with abundant reclaimable RAM after previous eviction. Compare peak increases and swap-out counts alongside absolute peak usage.

## Measurement and safety

- `bench/meter.c` reuses Mach CPU and VM statistics, sysctl swap use and libproc RSS scanning. It samples after a 20 ms wait plus collection and launch overhead. The probe times spawn and wait for `/usr/bin/true` at normal priority. This captures process-launch latency. It excludes wake-up delay, so the report also counts sample gaps ≥250 ms. A foreground stall is a probe ≥100 ms. Those counts can overlap.
- The command reports its own CPU time and peak RSS through `getrusage`. Aggregate RSS sums simultaneous samples across the driver’s workload descendants, excluding the driver, meter, probe and separate daemon. Brief peaks can be missed and shared pages can be counted twice. The reported worker overlap comes from successfully completed workers' timestamps. The report omits overlap for cancelled batches.
- Batch time starts before the first launch and ends when all exits are observed. Job latency includes queueing. VM counters include all host activity, including other applications. Page-outs and swap-outs are distinct macOS counters. Peak growth is the largest sampled swap usage above the first sample. Samples through cleanup are retained for cancelled windows.
- The harness refuses to start a batch at critical pressure or below 13 GiB free disk. During a batch it cancels its own commands on critical pressure sustained for 750 ms, swap growth over 9 GiB, a probe above 750 ms, disk reserve below 10 GiB, unexpected worker exit or a 145 s timeout. Each executing worker also arms a 75 s alarm. These are best-effort safeguards and cannot prevent every OS stall.
- A watchdog cancellation is recorded separately from unexplained SIGKILL or allocation failure. The harness checks its own workload and does not inspect other apps' termination histories. No claim about host-wide OOM events follows from worker exit codes. Interrupted trials contribute to event counts and have their own observed-window metrics. They are excluded from completion-time estimates.
- The recorded trials include a resumed run with unchanged workload and thresholds. The driver waits 20 seconds after critical-pressure cancellation, rechecks pressure, and skips additional attempts for a policy and size after two guard stops. An isolated run directory can be resumed with `python3 bench/heavy/run.py --out PATH --resume` at the same project path and with the same executable and training configuration.

## Artifacts

- `machine.json`, `training.json`, `training.csv`, `seed.tsv` record calibration and benchmark-relevant host details. Saved snapshots omit wall-clock timestamps and free-disk figures; disk headroom is still checked at runtime.
- `runs.jsonl` records each attempted batch including worker status, elapsed times, guard decisions, pressure, baseline and ending swap usage.
- `ROUND-SIZE-POLICY.csv` contains elapsed seconds, RSS and swap in bytes, cumulative page and swap counters, pressure level and probe milliseconds. Zero probe entries at trace boundaries are excluded.
- `python3 bench/heavy/summarize.py bench/heavy/results` verifies the saved counters, probe quantiles, compressed lengths, seeds and completion counts, then regenerates the chart, tables and machine-readable statistics. It runs no load.
