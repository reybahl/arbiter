# arbiter

Queue builds, lease ports and coordinate shared caches across coding agents on one Mac.

![Six and eight workspaces running Rust builds, TypeScript checks, Python tests and HTTP servers](bench/real/results/comparison.svg)

At eight workspaces, adaptive scheduling cut median check latency from **7.04 s to 1.30 s** compared with a two-job cap. The whole batch took **1.02 s longer**. Both policies eliminated server bind retries in this run.

[Results and raw traces](bench/real/results/SUMMARY.md) · [How we measured](bench/real/README.md) · [Command reference](docs/usage.md)

## Install

macOS with Apple Command Line Tools. One C11 executable, about 73 KiB on Apple Silicon. No runtime packages or background service to install.

```sh
git clone https://github.com/reybahl/arbiter.git
cd arbiter
make install
export PATH="$HOME/.local/bin:$PATH"
arbiter hook install
```

Restart your agents. In Codex, review the new hook with `/hooks`. Use `arbiter hook status` to inspect the files or `arbiter hook uninstall` to remove the integration. To configure one client, use `arbiter hook install claude`, `codex` or `opencode`.

`./install.sh` also builds and installs from this checkout. Both installers accept `PREFIX` and leave your shell profile alone. Five clean builds on an M3 Pro took a median 0.26 s, excluding the clone and toolchain setup.

## Use it

Claude Code and Codex get a Bash PreToolUse hook. OpenCode gets a local plugin. They wrap simple invocations of `cargo build/test/check`, `tsc`, `next build`, `pytest`, and `npm/pnpm/bun install`. Shell pipelines, env assignments, expansions and watch commands pass through. Set `ARBITER_BYPASS=1` to skip automatic wrapping. Prefer PATH? Run `arbiter shims install` and use the export it prints in your agent environment.

```sh
arbiter top                                    # q or Ctrl-C to leave
arbiter run --policy=fixed:2 -- cargo build
arbiter run --port=3000 -- npm run dev         # server must read PORT
arbiter run --lock="$PWD/app.db" -- ./migrate
```

The first request starts a per-user daemon on `~/.local/run/arbiter.sock`. It exits after 30 idle seconds. A wrapper owns each lease, and the daemon reclaims it on disconnect. Tools must honor the assigned port. Unrelated applications can race the handoff.

## Pick a policy

Set `ARBITER_POLICY` before launching an agent, or pass `--policy` to `run`.

| Policy | Good fit | Trade-off |
|---|---|---|
| `fixed:2` | Keeping the foreground responsive | Short checks can wait behind two builds. |
| `fixed:3` | More build throughput on a machine with headroom | Higher peak memory. Tested in the [earlier pressure study](bench/v2/results/SUMMARY.md). |
| `adaptive` · default | Short checks alongside larger builds | Uses live RSS, prior peaks and OS pressure. Conservative estimates can leave cores idle. |

## What won on this Mac?

Eight isolated workspaces, three trials per policy. Times and memory are medians. Retries are totals. All batches finished.

| Policy | Whole batch | Check p50 | Foreground p99 | Peak RSS | Bind retries |
|---|---:|---:|---:|---:|---:|
| Unscheduled | **8.78 s** | 2.13 s | 18.79 ms | 1.95 GiB | 21 |
| `fixed:2` | 12.60 s | 7.04 s | **6.01 ms** | 1.43 GiB | 0 |
| `adaptive` | 13.62 s | **1.30 s** | 9.52 ms | **1.34 GiB** | 0 |

Unscheduled execution finished fastest. The foreground probe measures process-launch latency. Both scheduled modes use identical port leases. The real repository mix produced little swap activity. See the [separate heavy stress test](bench/heavy/results/SUMMARY.md) for critical-pressure cancellations.

## Reproduce

```sh
make test       # policy, process lifetime, hooks, shims and terminal restore
make test-codex # optional end-to-end check of your installed Codex hook
make sanitize   # same tests with ASan and UBSan
make bench      # fetch pinned sources, warm up, run 18 measured batches
```

Tests use Python 3 and Node. The [benchmark](bench/real/README.md) also needs Python 3.12+, pytest, Cargo, Rust and tsc. It builds regex, checks Zod, tests PyPA packaging and validates loopback HTTP responses. A watchdog stops work under sustained critical pressure. To regenerate just the chart and tables, run `python3 bench/real/summary.py`.

On macOS versions where Apple's bundled ASan stalls during startup, use `make sanitize CC="$(brew --prefix llvm)/bin/clang"` with upstream LLVM installed.

[MIT](LICENSE)
