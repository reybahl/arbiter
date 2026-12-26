# Operating arbiter

## Agent wiring

Run `arbiter hook install` after installing the binary at its permanent path. In a terminal, use ↑/↓ to move, Space to toggle and Enter to install the selected hooks. Existing hooks stay installed until explicitly removed. Without a terminal this command installs all five adapters. To select just one, add `claude`, `codex`, `opencode`, `cursor` or `antigravity`. The same selector works with `status` and `uninstall`.

| Adapter | Default file | Mechanism |
|---|---|---|
| [Claude Code](https://code.claude.com/docs/en/hooks) | `~/.claude/settings.json` | Bash PreToolUse. Returns the original input with the command prefixed. Does not set an approval decision. Also loaded natively by Grok Build 2.x. |
| [Codex](https://learn.chatgpt.com/docs/hooks) | `~/.codex/hooks.json` | Bash PreToolUse. Codex requires an allow decision with updatedInput for rewrites. Review the definition with `/hooks`. No PermissionRequest handler is installed. |
| [OpenCode](https://opencode.ai/docs/build/plugins/server/) | `~/.config/opencode/plugins/arbiter.js` | Local server plugin for the v2 tool execution hook and the v1 object interface. |
| [Cursor](https://cursor.com/docs/agent/hooks) / Grok Build | `~/.cursor/hooks.json` | Shell `preToolUse`. Returns `updated_input` with the command prefixed. Does not override permission settings. Grok Build 2.x uses the Claude Code adapter above by default unless `cursor_hook_entries = true`. |
| Antigravity | `~/.gemini/config/hooks.json` | `run_command` PreToolUse under top-level `"arbiter"`. Returns `overwrite.CommandLine` with the command prefixed. |

The installer respects absolute `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, `XDG_CONFIG_HOME`, `CURSOR_CONFIG_DIR` and `GEMINI_CONFIG_DIR`. It checks the selected files before writing, makes per-file atomic replacements, and preserves unrelated JSON spans. It refuses conflicting files, symlinks at the destination, unsupported JSON and files of 1 MiB or more. It never edits shell startup files or grants itself hook trust. Status inspects local files and cannot attest to the agent's trust or sandbox settings. Restart the agent after changes. Uninstall before moving the binary.

### How automatic selection learns

A hook accepts simple literal commands that resolve to an executable. It only prepends a quoted path and flags. The original shell text remains intact. Shell operators, pipelines, substitutions, assignments, multiline input, unresolvable names, ambiguous escaping, shell builtins and known interactive/watch modes are skipped. Aliases or functions that shadow external executables and unusual shell semantics can still be ambiguous. Use the bypass for them.

Try `arbiter explain -- make check` in the working directory. It reports the current decision and the last sample without executing the command. This shows the decision for argv, assuming the original shell input is eligible. It cannot reconstruct shell syntax that has already been evaluated.

1. **Observe.** A new command starts immediately under a lightweight parent using `wait4`. It inherits normal streams, PORT and TMPDIR and gets no lease. The first run doesn't occupy a scheduler slot or appear in `top`. First runs with different profile keys can still oversubscribe the host. Use explicit `arbiter run` for a guaranteed first-run reservation.
2. **Manage.** A run reaching either 128 MiB peak RSS or 0.5 CPU-seconds promotes the next identical invocation. CPU time includes reaped child work. Waiting for network or disk alone does not qualify. Kernel peak RSS can undercount concurrent children. A failed expensive build can still promote. Three light successes are required to leave managed execution. Failed light runs do not demote a job.
3. **Pass.** A cheap successful first run skips the queue on repeats. The hook can omit the rewrite entirely for a cache hit. After 15 minutes the next invocation is remeasured. The same logic runs after shell argument parsing for shims and automatically wrapped commands.

The client stores up to 256 recent samples in `auto.tsv` in the private runtime directory. Keys hash the learning scope and exact argv. The other columns are RSS bytes, CPU seconds, sample time and cooldown count. No raw arguments are written. Changes in flags or working subdirectory train separately. Different input contents or environment values with identical argv reuse history until resampling. This cache decides whether to queue. The daemon's `profiles.tsv` estimates resource needs once queued.

Shared-cache protections apply immediately for Cargo build, test and check, and npm, pnpm or Bun install, i, ci and add. These are lock rules. Automatic scheduling of other executables is based on their observed cost. Explicit `arbiter run` always requests managed execution, independent of automatic history.

Set `ARBITER_BYPASS=1` in the agent environment to disable automatic wrapping. Prefixing a single command with it also works. Missing tool events or a sandbox that denies the binary or its Unix socket can prevent integration. This is a local coordinator, not an enforcement boundary.

### Shared learning across Git worktrees

Arbiter reads the nearest Git metadata directly. It resolves the checkout’s `.git` directory or pointer file and the optional `commondir` pointer, including relative paths. It runs no Git subprocess. Linked worktrees of the same local repository share both automatic decisions and daemon CPU and memory estimates. The worktree-relative directory and exact command arguments must match. Branch and commit names are deliberately absent.

| Example | Shares history? |
|---|---|
| `make check` in `api/` on two linked branches | Yes |
| `make check` in `api/` and `web/` | No |
| `make check` and `make check FAST=1` | No |
| Two clones of the same remote | No |
| Arguments containing distinct absolute checkout paths | No |

`arbiter explain -- make check` shows `scope=repository` when Git discovery succeeds. With no usable Git metadata the scope stays the physical directory. Normal main-checkout keys from 0.2.0 continue to work. Legacy entries learned only under a linked checkout's old absolute path cannot be mapped back from a hash. They can require one new sample. Moving the common Git directory changes the identity.

When several worktrees encounter the same unknown or expired command together, a per-profile byte-range lock selects one observer. Other invocations wait on its process exit for up to ten seconds and recheck history. If no usable sample is available they request conservative managed admission. The OS releases the lock even if the observer dies. The wait is outside the daemon queue and is absent from `top`.

Only estimates and decisions cross worktrees. The default agent key, implicit cache locks, and coalescing still use physical paths. Even with identical `--coalesce` values, different checkouts run their own commands. Explicitly sharing an absolute cache path still serializes contenders. Branches with different inputs can have different actual costs despite sharing estimates.

### Verify automatic Codex interception

Once you have trusted the hook in `/hooks`, start a fresh Codex session. Simple external calls such as `make test`, `python3 tests/test.py` and `cc --analyze arbiter.c` are eligible for learning. A short job can finish between dashboard frames, so check the session's jobs-run counter too.

From the checkout, `make test-codex` tests the installed integration using two ephemeral Codex CLI invocations, one direct and one using code mode. It requires Codex CLI (tested with 0.179.0), Python 3 and make on PATH. A loopback fixture issues plain `make check` in a fresh Git checkout, then in a second linked worktree. The first run spends 0.55 CPU-seconds on a local test and the second must receive an Arbiter lease. It does not send the prompt to a model, approve hooks or alter agent settings. Normal local Codex startup hooks still apply. The check requires the actual command event to contain the automatic rewrite, a successful exit and a worker reporting an Arbiter lease. Run it with `ARBITER_BYPASS` and `ARBITER_ACTIVE` unset.

### PATH option

```sh
arbiter shims install
export PATH="$HOME/.local/run/shims:$PATH"
ARBITER_BYPASS=1 cargo test
```

Only change PATH inside the agent's environment. By default the installer creates symlinks for cargo, tsc, pytest, next, npm, pnpm and bun. To choose your own instead, pass names such as `arbiter shims install make go python3`. Each name must resolve to the real executable elsewhere on PATH. The installed shim names limit PATH coverage only. Hooks do not need them. Shims operate on already parsed argv, so the shell still manages pipes and quoting. A matched executable inside a pipeline can be scheduled. Automatic wrappers skip nested jobs through `ARBITER_ACTIVE`. Use either hooks or shims in a session. To remove shims, remove their directory from PATH.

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
- RSS/peak is live process-tree RSS versus initial predicted peak, in MiB. After a 250 ms ramp adaptive admission holds remaining predicted growth plus 64 MiB per job. A missing sample restores the full reservation. Active workers can still exceed a prediction. No hard CPU or RAM limit is imposed.
- `jobs run` counts registered commands. `busy ports avoided` counts preferred-port redirects. `max RSS deferred` is the high-water sum of predicted peaks waiting in the queue. Actual savings versus an alternate execution are unknowable from one run. Counters last for the daemon session.
- Up to 256 profiles persist in `profiles.tsv`. Columns contain a learning-scope and argv hash, successful count, estimated peak bytes, CPU seconds and wall seconds. No source text or raw argv is stored. Disable color with `NO_COLOR=1`. Redirected output and `top --once` give a plain snapshot.


## Updating a source installation

`arbiter update --check` builds the latest published stable release in a temporary directory and compares the resulting bytes against the installed executable. A different compiler can produce a different build even at the same version. `arbiter update` performs the same check and atomically replaces the binary when it differs. A missing release, download or build failure leaves the installed executable intact; it never silently falls back to main.

Set `ARBITER_VERSION=v0.3.0` for a pinned release or `ARBITER_VERSION=main` for a development build. This setting applies to the invocation, not future updates. Pinned source must report the requested version before it can replace an installation.

The target is the running executable in its original bin directory, including custom prefixes. There is no automatic background download. The current daemon can finish its jobs. Once it exits after idle, the next client starts the updated version. Close any open dashboard to allow idle shutdown. For a Git checkout, use `git pull --ff-only` and `make install`. For a Homebrew-managed copy, use `brew upgrade arbiter`.
