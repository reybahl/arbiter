# arbiter

**A shared build queue for Claude Code, Codex, OpenCode, Cursor (Grok Build) and Antigravity on macOS (Apple Silicon).**

Eight Git worktrees still share one Mac. Arbiter learns how much CPU and memory your commands use, lets small checks run while big builds wait, and leases ports to dev servers. Built for memory-tight Macs (16–24 GiB) running 4–8 parallel worktrees where swap pressure, UI stalls and cache races hurt more than raw batch speed.

[![Eight workspaces on an M3 Pro. Starting everything at once peaked at 1,997 MiB of workload RSS. Adaptive scheduling peaked at 1,368 MiB.](bench/real/results/memory.svg)](bench/real/results/SUMMARY.md)

We submitted three Rust builds, three TypeScript checks and two pytest runs together. Adaptive scheduling cut the workload’s **peak memory by 31.5%** compared with starting everything at once. The full batch, including HTTP tests, took **13.62 s instead of 8.78 s**.

[Install](#install) · [Check times](#when-do-you-get-your-results) · [Port retries](#what-about-port-3000) · [Compare policies](#pick-a-policy) · [Full benchmark](bench/real/results/SUMMARY.md)

## Install

macOS (Apple Silicon) with Apple Command Line Tools. One C11 executable, about 90 KiB. No runtime packages or background service to install.

```sh
curl -fsSL https://github.com/reybahl/arbiter/releases/latest/download/install.sh | sh
```

Use **↑ / ↓** to move, **Space** to select agents and **Enter** to confirm. Restart the selected agents. In Codex, review the hook with `/hooks`. Run `arbiter top` to watch the queue.

Disable for one command or session with `ARBITER_BYPASS=1`. Uninstall cleanly:

```sh
arbiter hook uninstall && rm -f ~/.local/bin/arbiter
```

<details>
<summary>Noninteractive setup, local builds and updates</summary>

The picker starts with detected agents selected. **A** toggles all. Clear all for a binary-only install. **Esc** cancels. Unchecked agents keep their existing settings.

Without a terminal the installer defaults to binary only. Replace `| sh` above with `| sh -s -- --hooks claude,codex` to pick agents explicitly. Use `--hooks all` or `--no-hooks` to skip the prompt.

[Inspect the installer](install.sh) before running it. It fetches the latest published stable release, builds in a temporary directory and installs to `~/.local/bin` without editing your shell profile. If needed, run `export PATH="$HOME/.local/bin:$PATH"`.

From a checkout or extracted source ZIP, use `./install.sh` to build that revision offline. Both `./install.sh` and `make install` accept an absolute `PREFIX`. Run `arbiter hook status` to check the files or `arbiter hook uninstall` to remove the integration.

Run `arbiter update --check` to compare with the latest stable release, `arbiter update` to upgrade in place, or `arbiter hook install` to reopen the picker. Updates keep your hooks and learned profiles. Set `ARBITER_VERSION=v0.3.0` to pin a version, or `ARBITER_VERSION=main` to opt into development builds. [Full command reference](docs/usage.md)

</details>

## When do you get your results?

A two-job limit treats a quick type-check and a full Rust build as equal. Once two builds take both slots, even a small test has to wait. Adaptive scheduling can admit a check that fits while larger jobs are running.

[![The fifth result returned at 2.51 seconds with adaptive scheduling and 8.02 seconds with two jobs at a time.](bench/real/results/checks.svg)](bench/real/README.md)

By the three-second mark, adaptive had returned **all five checks** in every trial. The two-job cap had returned two. If you needed the last check before editing again, you got it **5.51 seconds sooner**. If you needed the whole batch, you waited **1.02 seconds longer**.

### What about port 3000?

When eight servers requested port 3000 at once, one got it. The other seven hit `EADDRINUSE` and had to try another port. Across the six- and eight-workspace trials, **36 of 42 server starts needed a retry** without Arbiter.

[![In the six- and eight-workspace trials combined, 36 of 42 server starts needed a retry without scheduling. Neither Arbiter policy needed a retry.](bench/real/results/ports.svg)](bench/real/results/SUMMARY.md#completion-and-collisions)

Both scheduled policies recorded **zero retries**. Arbiter checks the preferred port before launch and passes an alternative through `PORT` when it’s busy. Preferred-port leasing is explicit (`arbiter run --port=3000 -- ...`) and requires your server to read `PORT`; automatic hooks exclude long-lived `* dev` commands and handle CPU/RAM scheduling and shared-cache locks instead. All servers eventually started, including those that retried.

## How it works

The agent calls `make check` as usual. A hook in Claude Code, Codex, Cursor (Grok Build) or Antigravity, or a local plugin in OpenCode, lets Arbiter measure the command. Nothing needs to change in your Makefile.

**Learn once across linked Git worktrees.** Run `make check` in `packages/api` on one branch and the same command in `packages/api` on another branch uses that measurement. Each checkout still executes its own command with its own output, port and temporary directory when scheduled.

| Automatic decision | What happens |
|---|---|
| **Observe** | The first eligible run starts immediately. A small wrapper measures CPU time and peak resident memory without assigning a port or changing the temp directory. |
| **Manage** | At 128 MiB peak RSS or 0.5 CPU-seconds, the next identical command at the same repository-relative path enters the scheduler. Three consecutive light successes return it to pass-through. |
| **Pass** | Cheap commands run directly. After 15 minutes the next run is sampled again. |

For managed jobs, Arbiter reads CPU and memory pressure from macOS. A build that usually peaks at 2 GiB and already occupies 1.5 GiB needs another 0.5 GiB of headroom, plus a safety margin. This lets a smaller job use the remaining space.

Shared-cache operations such as `cargo build` and `npm install` still take a lock on the first run. Shell pipelines, assignments, substitutions and recognized interactive commands pass through. Use `ARBITER_BYPASS=1` to opt out. For custom PATH shims, try `arbiter shims install make go`.

```sh
arbiter explain -- make check                  # inspect the automatic decision
arbiter top                                    # managed jobs only, q to leave
arbiter run --policy=fixed:2 -- cargo build
arbiter run --port=3000 -- npm run dev         # server must read PORT
arbiter run --lock="$PWD/app.db" -- ./migrate
```

**Use explicit `arbiter run` when the first run must be capped.** For simultaneous first runs of the same command across worktrees, one observes and the others wait up to ten seconds for its result. Different commands can still overlap. The first managed request starts a local Unix-socket daemon. It exits after 30 idle seconds. An unrelated application can still race a port handoff.

## Pick a policy

Automatic selection chooses which commands to schedule. Set `ARBITER_POLICY` to choose how they share capacity, or pass `--policy` to an explicit `run`.

| Policy | Good fit | Trade-off |
|---|---|---|
| `fixed:2` | Keeping the foreground responsive | Short checks can wait behind two builds. |
| `fixed:3` | More build throughput on a machine with headroom | Higher peak memory. This benchmark didn’t test three slots. |
| `adaptive` · default | Short checks alongside larger builds | Uses live RSS, prior peaks and OS pressure. Conservative estimates can leave cores idle. |

### What changed with eight workspaces?

With adaptive scheduling, the median TypeScript or pytest result came back in **1.30 seconds instead of 7.04** with a two-job cap (`fixed:2`). That’s **81% less waiting** than a two-job cap, including time in the queue. Compared with running unscheduled, median checks were **39% faster** (`1.30 s` vs `2.13 s`), the slowest check was slightly slower (`2.48 s` vs `2.23 s`), and the full batch took **55% longer** (`13.62 s` vs `8.78 s`). At six workspaces, unscheduled beat adaptive on both check and batch latency.

[![Six and eight workspaces compared by check latency, foreground launch time, peak memory and total batch time. Adaptive returned checks fastest at eight workspaces. The two-job cap had the lowest foreground p99.](bench/real/results/comparison.svg)](bench/real/results/SUMMARY.md)

**The two-job cap kept the foreground most responsive.** While the builds ran, we repeatedly launched `/usr/bin/true`. With eight workspaces, the 99th percentile fell from 18.79 ms unscheduled to 6.01 ms with the cap, a **68% reduction**. Starting everything at once finished the batch fastest.

<details>
<summary>Eight-workspace measurements and test conditions</summary>

| Policy | Whole batch | Check p50 | Foreground p99 | Peak RSS | Bind retries |
|---|---:|---:|---:|---:|---:|
| Unscheduled | **8.78 s** | 2.13 s | 18.79 ms | 1.95 GiB | 21 |
| `fixed:2` | 12.60 s | 7.04 s | **6.01 ms** | 1.43 GiB | 0 |
| `adaptive` | 13.62 s | **1.30 s** | 9.52 ms | **1.34 GiB** | 0 |

Each policy ran three times on an 11-core M3 Pro with 18 GiB RAM. Times and memory are medians. Retries are totals for eight workspaces only. All batches finished. The benchmark used explicit scheduling with warmed profiles. It did not time automatic learning or model inference. Swap activity was low.

[Method and sources](bench/real/README.md) · [All 18 trials and raw traces](bench/real/results/SUMMARY.md)

</details>

## Reproduce

```sh
make test       # policy, process lifetime, hooks, shims, terminal and installer
make test-codex # optional end-to-end check of your installed Codex hook
make sanitize   # core and integration tests with ASan and UBSan
make bench      # fetch pinned sources, warm up, run 18 measured batches
python3 bench/real/summary.py   # verify saved data and rebuild the tables offline
```

Tests use Python 3 and Node. The [benchmark](bench/real/README.md) also needs Python 3.12+, pytest, Cargo, Rust and tsc. It builds regex, checks Zod, tests PyPA packaging and validates loopback HTTP responses. A watchdog stops work under sustained critical pressure.

On macOS versions where Apple's bundled ASan stalls during startup, use `make sanitize CC="$(brew --prefix llvm)/bin/clang"` with upstream LLVM installed.

[MIT](LICENSE)
