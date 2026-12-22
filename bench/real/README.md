# Mixed repositories on macOS

[Results](results/SUMMARY.md) · [Raw trial log](results/runs.jsonl) · [Versions, source digests and trial order](results/machine.json)

Run `make bench` from the root with Apple Command Line Tools, Python 3.12+, pytest on PATH, Rust and Cargo, Node and tsc. The driver creates a timestamped directory here. It never overwrites the checked-in run. To verify the recorded results and rebuild the numeric tables offline, use `python3 bench/real/summary.py`. The SVGs illustrate this recorded run.

## What runs

| Workspace | Upstream source | Timed command |
|---|---|---|
| 1, 4, 7 | [regex 1.13.2](https://crates.io/crates/regex/1.13.2) | `cargo build --locked --offline -j 3` |
| 2, 5, 8 | [Zod v3.23.8](https://github.com/colinhacks/zod/tree/v3.23.8) | `tsc --noEmit --strict --target es2020 --module commonjs --skipLibCheck src/index.ts` |
| 3, 6 | [packaging 24.2](https://pypi.org/project/packaging/24.2/) | `pytest -o addopts= -q tests/test_licenses.py tests/test_utils.py` |

The six-agent run uses the first six rows of work in this mapping. These are real upstream sources executed locally. No coding model, agent API, token generation or synthetic memory worker participates. The driver downloads three archives, checks pinned SHA-256 digests and extracts independent source trees into a temporary directory. Cargo fetches locked dependencies before timing. Python imports the checkout's `src` directory with external pytest plugins and bytecode writes disabled. Each test job must pass 54 upstream tests.

Every batch has two waves. First, submit all builds and checks in the order above with a common release time. Cargo target directories are removed before each batch. Incremental compilation and debug info are disabled. The crate's own optimized dev profile stays in effect. Then every workspace starts a Python loopback HTTP server, validates its actual README via 12 GET requests and shuts down. Each server requests 3000. An address-in-use error triggers one retry on a kernel-selected port. HTTP is reported separately from check latency.

The second wave intentionally synchronizes the server starts to make collisions reproducible. A redirection means the daemon assigned another port. A retry means the server itself received EADDRINUSE. A pending lease, an unrelated service, or socket reuse behavior may also cause redirection. The two scheduled policies get exactly the same leasing behavior. Avoided retries cannot be attributed to the admission algorithm alone.

## Controls

- Unscheduled starts the upstream commands directly. Fixed and adaptive both use the actual CLI and fresh private daemon directories. Neither uses preemption. The fixed mode limits the shared queue to two simultaneous commands and includes the wrapper and resource leases.
- One unscored eight-workspace fixed run warms filesystem caches and supplies 16 command profiles. Every scheduled trial starts from the same saved profile data. Profiles are specific to the working directory and argv. Each reproduction trains its own seed.
- Three rounds use a deterministic shuffle of sizes and policy order with seed 8201. Task order within a wave is held constant so different policies get the same arrivals. This particular order affects queue delays. There is a three-second gap between timed windows. Startup, source acquisition, target cleanup and training are excluded.
- Batch time covers both waves. Per-job latency includes queue time, process startup and exit detection from the wave's release. Cargo is the heavy class. The light-check aggregate combines tsc and pytest, which are submitted to the CLI as medium and light. The results also break those two commands out separately.
- The meter samples workload descendants roughly every 20 ms plus measurement cost, excluding the driver, foreground probe and separate daemon. Summed resident sizes may double-count shared pages and miss short peaks. The foreground proxy times spawning and waiting for `/usr/bin/true`. It measures process launches, not keyboard or frame latency.
- Peak swap growth is the largest sampled increase over that batch's start. Paging and swap counters include unrelated processes. Zero growth is possible while other pages are swapped out. The comparison bars show medians across completed trials. The tables include interpolated p90 values and maximum swap increases are available in the trial ledger.
- Saved host snapshots omit wall-clock timestamps and free-disk figures. Hardware and software versions, VM measurements and trial order remain available for interpreting the results.
- The pressure watchdog refuses to start under critical pressure or below 13 GiB disk headroom. It cancels the batch after 750 ms of sustained critical pressure, over 9 GiB of swap growth, a foreground probe over 750 ms, less than 10 GiB of free disk, a failed command, 75 seconds per wave or 145 seconds per batch. A meter that supplies no complete sample for one second aborts the run. Command output goes to temporary files so a full pipe cannot block a worker. After a pressure cancellation it waits 20 seconds and checks recovery. After two interventions it skips further attempts for that size and policy. The watchdog is best effort. Avoid benchmarking during important live work.

## Reading the figures

- [Check completion](results/checks.svg) sorts the five check completion times within each eight-workspace run. Each dot is the median time to that numbered result across three runs. The final dot measures time to the fifth result, while check p50 measures time to the third.
- [Memory](results/memory.svg) plots the measured traces. The darker line in each panel is the actual run with the median peak workload RSS. Both panels use identical time and memory scales.
- [Port retries](results/ports.svg) groups server starts by trial. For each policy, three trials at six workspaces and three at eight give 42 starts. Each server retries at most once. All of them eventually served the expected file.
