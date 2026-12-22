# Operating arbiter

## Agent wiring

Run `arbiter hook install` after installing the binary at its permanent path. The command configures all three adapters for the current user. To select just one, add `claude`, `codex` or `opencode`. The same selector works with `status` and `uninstall`.

| Adapter | Default file | Mechanism |
|---|---|---|
| [Claude Code](https://code.claude.com/docs/en/hooks) | `~/.claude/settings.json` | Bash PreToolUse. Returns the original input with the command prefixed. Does not set an approval decision. |
| [Codex](https://learn.chatgpt.com/docs/hooks) | `~/.codex/hooks.json` | Bash PreToolUse. Codex requires an allow decision with updatedInput for rewrites. Review the definition with `/hooks`. No PermissionRequest handler is installed. |
| [OpenCode](https://opencode.ai/docs/build/plugins/server/) | `~/.config/opencode/plugins/arbiter.js` | Local server plugin for the v2 tool execution hook and the v1 object interface. |

The installer respects absolute `CLAUDE_CONFIG_DIR`, `CODEX_HOME` and `XDG_CONFIG_HOME`. It checks the selected files before writing, makes per-file atomic replacements, and preserves unrelated JSON spans. It refuses conflicting files, symlinks at the destination, unsupported JSON and files of 1 MiB or more. It never edits shell startup files or grants itself hook trust. Status inspects local files and cannot attest to the agent's trust or sandbox settings. Restart the agent after changes. Uninstall before moving the binary.

The allowlist covers literal `cargo build`, `cargo test`, `cargo check`, `tsc`, `next build`, `pytest`, and `install` under npm, pnpm and bun. It preserves literal quotes and arguments by prepending a shell-quoted path to the original command. Pipes, shell operators, multiline input, env assignments, expansions, ambiguous escaping, absolute tool paths, interactive shells and known watch/debug flags pass through untouched. Commands using aliases, worktree-specific functions or unusual shells should use an explicit wrapper or bypass. A hook never evaluates the supplied shell string.

Set `ARBITER_BYPASS=1` in the agent environment to disable automatic wrapping. Prefixing a single command with it also works. Missing tool events or a sandbox that denies the binary or its Unix socket can prevent integration. This is a local coordinator, not an enforcement boundary.

### Verify automatic Codex interception

Once you have trusted the hook in `/hooks`, start a fresh Codex session. A shell call such as `pytest -q` is eligible. `make test`, `python3 tests/test.py` and `cc --analyze arbiter.c` pass through. A short job can finish between dashboard frames, so check the session's jobs-run counter too.

From the checkout, `make test-codex` tests the installed integration using two ephemeral Codex CLI invocations, one direct and one using code mode. It requires Codex CLI (tested with 0.179.0), Python 3 and pytest on PATH. A loopback fixture supplies a fixed plain pytest tool request in a temporary workspace. It does not send the prompt to a model, approve hooks or alter agent settings. Normal local Codex startup hooks still apply. The check requires the actual command event to contain the automatic rewrite, a successful exit and a worker reporting an Arbiter lease. Run it with `ARBITER_BYPASS` and `ARBITER_ACTIVE` unset.

### PATH option

```sh
arbiter shims install
export PATH="$HOME/.local/run/shims:$PATH"
ARBITER_BYPASS=1 cargo test
```

Only change PATH inside the agent's environment. The installer makes seven symlinks and prints the correct export for a custom runtime directory. Shims operate on already parsed argv, so the shell still manages pipes and quoting. A matched executable inside a pipeline can be scheduled. Automatic wrappers skip nested jobs through `ARBITER_ACTIVE`. Use either hooks or shims in a session. To remove shims, remove their directory from PATH.

## Scheduling and leases

```sh
arbiter run --policy=fixed:3 --class=heavy -- cargo build
arbiter run --agent=review --class=light -- pytest -q
arbiter run --port=3000 -- npm run dev
arbiter run --lock="$PWD/state.sqlite" -- ./migrate
arbiter top --once
arbiter profiles
```

Set `ARBITER_POLICY` for all participating agents. A command flag overrides the environment. If policies mix, active fixed leases constrain subsequent admissions. An arriving fixed job also requires the number already running to be below its own cap. Fixed modes still respect critical-pressure protection and locks. Choose the same policy for every client for predictable results.

The first client launches a per-user daemon at `~/.local/run/arbiter.sock`. It blocks in kqueue, wakes for socket activity and rechecks pressure at 150 ms intervals only when admission or optional preemption needs it. The daemon exits after 30 idle seconds. Set `ARBITER_IDLE` before launch to change that interval. An absolute private `ARBITER_HOME` creates a separate session. The protocol assumes cooperating processes of one user. Close old sessions before upgrading a running daemon.

Each command receives a temporary directory and an `ARBITER_SOCKET` path for its own Unix socket. The daemon allocates a loopback TCP port and exports `PORT`. Explicit `run` replaces PORT. Automatic wrappers preserve an existing PORT. Applications must use the supplied value. A conventional server needs to bind the port itself, so an unrelated process can race the handoff. A preferred port in use or already leased redirects to an ephemeral port.

Cargo locks `CARGO_TARGET_DIR` or the current directory's target. Common package installs lock node_modules. Set one shared absolute `--lock` for custom workspace paths. Only participating commands coordinate. Optional `--coalesce=KEY` joins identical in-flight work by directory, argv, lock and key. Include relevant environment or input versions in the key. Followers share exit status without output. Use this only for idempotent work. Experimental `--preempt` allows brief STOP/CONT pauses for noninteractive groups without an explicit lock. A pause retains resident memory.

A gate keeps the command from executing before PID registration. The wrapper owns the lease connection. Child exit uses wait4. On wrapper loss, the daemon kills its registered noninteractive process group or the direct child for a terminal job. Temporary contents are removed on release. Detached grandchildren, daemon crashes and rogue processes fall outside this lifecycle.

## What top measures

- RAM availability estimates free pages plus 75% of the smaller of file-backed and inactive pages. The bars show estimated unavailable RAM and allocated swap usage. The pressure label comes from macOS. Swap-out rate uses logical pages.
- RSS/peak is live process-tree RSS versus initial predicted peak, in MiB. After a 250 ms ramp adaptive admission holds remaining predicted growth plus 64 MiB per job. See the [accounting details](../bench/v2/README.md). Active workers can still exceed a prediction. No hard CPU or RAM limit is imposed.
- `jobs run` counts registered commands. `busy ports avoided` counts preferred-port redirects. `max RSS deferred` is the high-water sum of predicted peaks waiting in the queue. Actual savings versus an alternate execution are unknowable from one run. Counters last for the daemon session.
- Up to 256 profiles persist in `profiles.tsv`. Columns contain a working-directory and argv hash, successful count, estimated peak bytes, CPU seconds and wall seconds. No source text or raw argv is stored. Disable color with `NO_COLOR=1`. Redirected output and `top --once` give a plain snapshot.
