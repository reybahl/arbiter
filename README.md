# arbiter

A single C11 executable for macOS that coordinates local commands using resource-aware admission, shared locks and per-job port leases. It starts a per-user Unix socket daemon on demand. No service installation, package dependencies, account, or network service is needed.

## Performance

Scheduling trades throughput against memory use and responsiveness; it is not a universal speedup. In the [mixed-workload measurements](bench/results/SUMMARY.md), unrestricted execution finished fastest, while a fixed two-command limit gave the lowest median memory footprint and foreground latency. Adaptive scheduling finished sooner than that fixed limit, with higher memory use and worse foreground tails.

The [memory-intensive benchmark](bench/heavy/README.md) and [delta-reservation benchmark](bench/v2/README.md) document different workloads, accounting changes and safety limits. Their results are specific to the recorded configurations and are not a randomized comparison between revisions. Port leasing can reduce bind retries independently of the admission policy.

Preemption is experimental and retains a paused job's memory. The small mixed workload recorded no swap-out pages, so it does not establish protection against swap thrashing. Its median paired wrapper overhead was 2.09 ms warm and 5.60 ms with fresh daemon launches; see the [tables and measurement limits](bench/results/SUMMARY.md).

![Medians and trial p90 by agent count](bench/results/comparison.svg)

## Use

Build with Apple's Command Line Tools. The optional test and benchmark drivers use Python 3.10 or newer.

```sh
make
./arbiter run --class=heavy -- cargo build
./arbiter run --agent=review --class=light -- pytest -q
./arbiter run --lock="$PWD/state.sqlite" -- ./migrate
./arbiter run -- sh -c 'echo "$PORT $TMPDIR $ARBITER_SOCKET"'
./arbiter top --once
./arbiter top
```

Use the absolute path to the executable in any agent's command template. The command runs in the caller's directory with its original standard streams. Exit status is propagated, including 128 plus the signal number. The terminal view refreshes each second until interrupted. Redirected output produces a single snapshot.

For opt-in PATH integration, run these in the agent's environment. The installer creates seven symlinks and prints the PATH setting. It leaves shell startup files alone.

```sh
./arbiter shims install
export PATH="$HOME/.local/run/shims:$PATH"
export ARBITER_AGENT=review
tsc --noEmit
ARBITER_BYPASS=1 npm ci
```

The shims cover cargo, tsc, pytest, next, npm, pnpm and bun. The real tool must already be on PATH. Nested shims bypass admission so children cannot deadlock on their parent's reservation. Wrap the individual expensive commands, since anything under one wrapper shares its reservation. For agents that invoke absolute paths, use `arbiter run` explicitly. Shims work only when the executable remains at the installed location.

## Scheduling and guarantees

- The daemon listens on `~/.local/run/arbiter.sock`. Set `ARBITER_HOME` to a short, absolute, user-owned directory to isolate a session. Default idle exit is 30 seconds. `ARBITER_IDLE` changes that interval at launch. Startup uses an advisory file lock and a second connection attempt. A dead socket is replaced on the next launch. The protocol assumes cooperating processes under the same user.
- The daemon blocks in `kevent` on socket activity. With ordinary running jobs or only lock conflicts there is no periodic wakeup. A 150 ms timeout rechecks changing pressure while resource waiters or eligible preemptible jobs exist. The daemon has no idle sampling loop. There are 100 connection slots, intended for 4–12 agents.
- Cold estimates are heavy 4 cores and 2,048 MiB, medium 2 and 512, light 1 and 192. Cargo and next start heavy, pytest light and other tools medium. A supplied class sets the initial prior. The agent key defaults to the physical working directory. Set `--agent=ID` or `ARBITER_AGENT` to group multiple worktrees or split several agents in one tree.
- The daemon reads Mach host CPU ticks and VM counters, logical CPU count, kernel pressure level and system swap usage. It reserves one core on larger systems and halves the CPU budget above 90% busy. Available memory is estimated as free pages plus 75% of the smaller of inactive and file-backed pages. It reserves 384 MiB and halves the remainder at warning pressure or above 8 MiB/s of swap-outs. Critical pressure or more than 64 MiB/s of swap-outs blocks new work. Otherwise a single oversized job can make progress alone. These are admission estimates. A command can still create many threads, exhaust memory or hold an undeclared lock.
- Among jobs that fit, prefer the agent with the fewest running jobs and then the oldest request. Three bypasses or two seconds of waiting reserve capacity for the oldest eligible request, allowing active jobs to drain. Progress assumes pressure subsides and running jobs finish.
- `arbiter profiles` prints the same five tab-separated columns stored in `profiles.tsv` under the runtime directory. They are a hash of physical working directory and exact argv, success count, estimated peak RSS in bytes, CPU seconds and wall seconds. The directory identifies the project at worktree granularity. Separate clones and subdirectories train independently. No source or argv text goes into this file. Successful runs update up to 256 profiles using `wait4`, an exponentially smoothed CPU and duration estimate, and a peak RSS estimate that decays slowly. CPU weight uses CPU seconds divided by wall time. Peak training uses the larger of the sampled process-tree high-water mark and the kernel-reported peak. Benchmark RSS is measured separately.
- At each decision the daemon reads the live resident bytes of the registered PID and its descendants. For the first 250 ms after registration it holds the full peak estimate. Afterward it holds only positive predicted growth plus 64 MiB per job. A missing root sample restores full charging. The estimate also covers regrowth to a previously observed peak. For an unknown command whose RSS remains within 8 MiB of its reference for at least half a second, the estimate can shrink to 125% of observed peak with a floor of half the cold prior. A change beyond the band restores the prior. Estimates do not impose a hard memory limit.
- `top` shows initial predicted peak (PEAK), sampled resident size (RSS) and charged reservation including the buffer (HELD), all in MiB. Measurements are event driven. A bounded process-tree walk may miss fast or deep descendants and summed RSS can count shared pages repeatedly.
- Each job receives a unique `TMPDIR`, an unused path `ARBITER_SOCKET` within it, and a loopback TCP `PORT` checked by binding port zero. Respect these variables in the application. The daemon prevents duplicate leases within its session. The probe socket must close before a conventional server can bind, so unrelated programs can race that handoff. The socket path is for the child to bind itself.
- A pipe holds execution until the wrapper registers the PID. The wrapper owns the lease connection. Child death is reaped with `wait4`. Unexpected wrapper disconnection triggers a kill of the registered noninteractive process group, or the direct child when attached to a TTY. Temporary contents are removed recursively on release. Run foreground commands that wait for their children. Detached descendants, terminal grandchildren and daemon crashes fall outside this lifecycle. A daemon crash can leave temporary directories or a paused job behind.
- Cargo automatically locks `CARGO_TARGET_DIR` or the local `target`. Common npm, pnpm and bun install commands lock `node_modules`. For a workspace root, a custom target flag, or a database, pass the same explicit `--lock=/absolute/path` to each contender. One lock per job. Only cooperating callers participate.
- Use `--coalesce=KEY` only for idempotent work where the same working directory, command, key and lock imply equivalent inputs. Include any relevant environment or input revision in the key. In-flight followers receive the leader's exit code and no output. A cancelled leader fails followers with status 125. There is no result cache.
- `--preempt` opts a background job into experimental group-wide STOP and CONT. Eligibility requires all three streams off-TTY and no declared lock. Under at least 85% CPU, warning pressure or elevated swap-outs, the daemon picks a heavier, then newer eligible group when multiple jobs are active. It targets 150 ms pauses with a 600 ms cooldown after resume. The reservation remains charged. Never opt in a foreground server or a holder of an implicit shared lock.

## Reproduce

```sh
make test
python3 bench/run.py
python3 bench/report.py bench/results
```

`make test` exercises bounded bypass, agent fairness, profile-based costs, memory admission, critical pressure, leases, both SIGKILL paths, lock serialization across worktrees, duplicate status and cancellation, shims, cleanup and restart. The benchmark additionally needs Node and tsc on PATH. Versions are recorded in [machine.json](bench/results/machine.json). New trials go to a fresh timestamped folder. The report command regenerates only the included tables and SVG from saved measurements.

1. Generate isolated directories for eight agents. Even agents compile 16 TypeScript modules with 720 typed mapping functions. Odd agents force a clean parallel C rebuild of 12 translation units with 504 functions via `make -Bs -j4`. Each agent then runs a Python unittest over generated JSON records, followed by a loopback HTTP server smoke test with a real request and 120 ms hold. The server tries the leased port or 3000 and retries on an ephemeral port after an address conflict. Failures abort the run. All policies execute the same commands.
2. Run an unscored eight-agent training pass to warm files and collect 24 profiles. Each adaptive trial starts with a separate daemon and an identical copy of the training set. The unbounded and two-slot controls use plain Python threads and a semaphore at command granularity. Preemption marks only the build commands. The comparison measures the combined scheduling and leasing policy. It does not isolate learning from class weights.
3. Shuffle size and policy order within seven rounds using seed 441. Start each batch at a barrier, wait for every agent and leave a 350 ms gap. Record each command from submission through completion, including queueing. Eighteen or 24 commands per trial make job p99 close to the slowest job. Seven trials give descriptive tail estimates with limited precision.
4. A separate C meter waits 20 ms between samples plus collection and probe time. It sums snapshot RSS over the driver's workload descendants, excluding the driver, meter, background daemon and probe. Short peaks may be missed and shared pages counted repeatedly. Mach page-in, page-out, swap-in and swap-out deltas, pressure and peak swap are host-wide. Kernel page size was 16 KiB. The foreground proxy measures spawning and waiting for `/usr/bin/true` at normal priority. It does not measure actual keyboard or display latency.
5. Compare 101 alternating direct and wrapped true launches, then seven batches of 500 warm pings. A separate 31-pair cold check uses new directories and 120 ms gaps. The two tests have different cadence and machine state. All raw times are retained. Within-trial percentiles and cross-trial median and p90 use linear interpolation.
