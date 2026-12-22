# arbiter

Queue builds, lease ports and coordinate shared caches across coding agents on one Mac.

![Six and eight workspaces running Rust builds, TypeScript checks, Python tests and HTTP servers](bench/real/results/comparison.svg)

At eight workspaces, adaptive scheduling cut median check latency from **7.04 s to 1.30 s** compared with a two-job cap. The whole batch took **1.02 s longer**. Both policies eliminated server bind retries in this run.

[Results and raw traces](bench/real/results/SUMMARY.md) · [How we measured](bench/real/README.md) · [Command reference](docs/usage.md)

## Install

macOS with Apple Command Line Tools. One C11 executable, about 90 KiB on Apple Silicon. No runtime packages or background service to install.

Run this in a terminal and pick your agents.

```sh
curl -fsSL https://github.com/reybahl/arbiter/releases/latest/download/install.sh | sh
```

Use **↑ / ↓** to move, **Space** to toggle an agent, **A** to select all or clear, and **Enter** to confirm. Detected agents start checked. Clear all for a binary-only install. **Esc** cancels. Unchecked agents keep their existing settings.

Restart the selected agents. In Codex, review the hook with `/hooks`.

**Installing through an agent or script?** Without a terminal the installer defaults to binary only. Replace `| sh` above with `| sh -s -- --hooks claude,codex` to pick agents explicitly. Use `--hooks all` or `--no-hooks` to skip the prompt.

[Inspect the installer](install.sh) before running it. It fetches the latest published stable release, builds in a temporary directory and installs to `~/.local/bin` without editing your shell profile. If needed, run `export PATH="$HOME/.local/bin:$PATH"`. The stable command becomes available when the first release is published.

From a checkout or extracted source ZIP, use `./install.sh` for the same picker and build that exact revision without a download. Both `./install.sh` and `make install` accept an absolute `PREFIX`. Use `arbiter hook status` to check the files or `arbiter hook uninstall` to remove the integration.

## Update

```sh
arbiter update --check    # compare with the latest build without installing it
arbiter update            # replace this installation in place
```

Both commands download and build the latest published stable release in a temporary directory. No clone is kept. Updating leaves your hooks and learned profiles alone. Set `ARBITER_VERSION=v0.3.0` to pin a version or `ARBITER_VERSION=main` to opt into development builds. Run `arbiter hook install` to reopen the picker. If you installed before 0.3.0, run the installer above once to get the update command. [Release process](docs/releases.md)

## Use it

Claude Code and Codex use a Bash PreToolUse hook. OpenCode uses a local plugin. Arbiter learns from the commands you run, including a custom `make check`, `go build` or `./verify`.

**Learn once across linked Git worktrees.** Run `make check` in `packages/api` on one branch and the same command in `packages/api` on another branch uses that measurement. Each checkout still executes its own command with its own output, port and temporary directory when scheduled.

| Automatic decision | What happens |
|---|---|
| **Observe** | The first eligible run starts immediately. A small wrapper measures CPU time and peak resident memory without assigning a port or changing the temp directory. |
| **Manage** | At 128 MiB peak RSS or 0.5 CPU-seconds, the next identical command at the same repository-relative path enters the scheduler. Three consecutive light successes return it to pass-through. |
| **Pass** | Cheap commands run directly. After 15 minutes the next run is sampled again. |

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
| `fixed:3` | More build throughput on a machine with headroom | Higher peak memory; not measured in the current benchmark. |
| `adaptive` · default | Short checks alongside larger builds | Uses live RSS, prior peaks and OS pressure. Conservative estimates can leave cores idle. |

## What won on this Mac?

This benchmark used explicit scheduling, without the automatic observation step. Eight isolated workspaces, three trials per policy. Times and memory are medians. Retries are totals. All batches finished.

| Policy | Whole batch | Check p50 | Foreground p99 | Peak RSS | Bind retries |
|---|---:|---:|---:|---:|---:|
| Unscheduled | **8.78 s** | 2.13 s | 18.79 ms | 1.95 GiB | 21 |
| `fixed:2` | 12.60 s | 7.04 s | **6.01 ms** | 1.43 GiB | 0 |
| `adaptive` | 13.62 s | **1.30 s** | 9.52 ms | **1.34 GiB** | 0 |

Unscheduled execution finished fastest. The foreground probe measures process-launch latency. Both scheduled modes use identical port leases. This repository mix produced little swap activity and does not establish protection against swap thrashing.

## Reproduce

```sh
make test       # policy, process lifetime, hooks, shims, terminal and installer
make test-codex # optional end-to-end check of your installed Codex hook
make sanitize   # core and integration tests with ASan and UBSan
make bench      # fetch pinned sources, warm up, run 18 measured batches
```

Tests use Python 3 and Node. The [benchmark](bench/real/README.md) also needs Python 3.12+, pytest, Cargo, Rust and tsc. It builds regex, checks Zod, tests PyPA packaging and validates loopback HTTP responses. A watchdog stops work under sustained critical pressure. To regenerate just the chart and tables, run `python3 bench/real/summary.py`.

On macOS versions where Apple's bundled ASan stalls during startup, use `make sanitize CC="$(brew --prefix llvm)/bin/clang"` with upstream LLVM installed.

[MIT](LICENSE)
