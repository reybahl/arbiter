#!/bin/sh
# Build locally from a checkout, or fetch main when run through a pipe.
# Keep the entry point last so a truncated download cannot start installation.
set -eu

fail() {
    printf 'arbiter: %s\n' "$*" >&2
    exit 1
}

fetch_source() {
    archive="$work/source.tar.gz"
    printf 'Fetching reybahl/arbiter (main)…\n'
    if ! curl -qfsL --proto '=https' --connect-timeout 10 --max-time 90 \
        https://codeload.github.com/reybahl/arbiter/tar.gz/refs/heads/main \
        -o "$archive"; then
        command -v gh >/dev/null 2>&1 ||
            fail 'Download failed. For a private repo use an authenticated GitHub CLI or a source checkout.'
        GH_PROMPT_DISABLED=1 gh api --hostname github.com repos/reybahl/arbiter/tarball/main >"$archive" ||
            fail 'Could not fetch the source from GitHub. Check repo access or use a source checkout.'
    fi
    tar -xzf "$archive" -C "$work/src" --strip-components 1 ||
        fail 'Could not unpack the source archive.'
}

# Emit only validated agent names. Word splitting and glob settings stay
# inside this subshell, including when parsing an interactive response.
selection() (
    set -f
    IFS=' ,'
    set -- $1
    [ "$#" -gt 0 ] || exit 1
    if [ "$#" -eq 1 ]; then
        case "$1" in
            all|a|4) printf 'all'; exit 0 ;;
            none|n|0) exit 0 ;;
        esac
    fi
    chosen=
    for item do
        case "$item" in
            claude|1) agent=claude ;;
            codex|2) agent=codex ;;
            opencode|3) agent=opencode ;;
            *) exit 1 ;;
        esac
        case " $chosen " in
            *" $agent "*) ;;
            *) chosen=${chosen:+"$chosen "}$agent ;;
        esac
    done
    printf '%s' "$chosen"
)

pick_hooks() {
    printf '\n  arbiter  /  Agent hooks\n\n'
    printf '%s\n' '  1  Claude Code' '  2  Codex' '  3  OpenCode' '' \
        '  4  All three' '  0  Binary only (default)' ''
    while :; do
        printf 'Choose one or more (e.g. 1,3), Enter to skip, or q to cancel: '
        IFS= read -r answer || exit 1
        case "$answer" in
            q|Q) printf 'Cancelled.\n'; exit 0 ;;
            '') hooks=; return ;;
        esac
        if hooks=$(selection "$answer"); then return; fi
        printf 'Choose 1, 2 or 3 in any combination, or 4 or 0 alone.\n'
    done
}

main() {
    hooks=
    case ${1:-} in
        -h|--help)
            printf '%s\n' 'Usage: ./install.sh [--hooks claude,codex,opencode|all | --no-hooks]' \
                'Choose agents interactively, or pass a comma-separated list.' \
                'Without a terminal the default is binary only.' \
                'Set PREFIX to change the install directory (default $HOME/.local).'
            return ;;
        --hooks)
            shift
            hooks=$(selection "$*") || fail 'Use --hooks claude,codex,opencode, a subset, or all.' ;;
        --no-hooks) [ "$#" -eq 1 ] || fail 'Too many arguments. Try --help.' ;;
        '') [ "$#" -eq 0 ] || fail 'Empty argument. Try --help.' ;;
        *) fail "Unknown option: $1. Try --help." ;;
    esac
    prefix=${PREFIX:-"$HOME/.local"}
    case "$prefix" in /*) ;; *) fail 'PREFIX must be an absolute path.' ;; esac
    [ "$(uname -s)" = Darwin ] || fail 'macOS is required.'
    xcrun --find clang >/dev/null 2>&1 || fail 'Install Apple Command Line Tools with xcode-select --install.'
    bin="$prefix/bin/arbiter"
    [ ! -d "$bin" ] && [ ! -L "$bin" ] || fail "Refusing to replace a directory or symlink at $bin."

    # stdin can contain the script itself (curl | sh). Read the controlling
    # terminal only when running interactively, never an agent's input pipe.
    if [ "$#" -eq 0 ] && [ -t 1 ] && ( : </dev/tty ) 2>/dev/null; then
        pick_hooks </dev/tty >/dev/tty
    fi

    unset CDPATH MAKEFLAGS MFLAGS MAKEFILES GNUMAKEFLAGS
    work=$(mktemp -d "${TMPDIR:-/tmp}/arbiter-install.XXXXXXXX")
    trap 'rm -r "$work"' EXIT
    trap 'exit 1' HUP INT TERM
    mkdir "$work/src"
    # Never use a Makefile from the caller's working directory in pipe mode.
    case "$0" in
        */install.sh|install.sh)
            src=$(cd "$(dirname "$0")" && pwd -P)
            if [ -f "$src/arbiter.c" ] && [ -f "$src/Makefile" ]; then
                cp "$src/Makefile" "$src/arbiter.c" "$src/"*.h "$work/src/"
            else
                fetch_source
            fi ;;
        *) fetch_source ;;
    esac

    make -s -C "$work/src" arbiter </dev/null
    version=$("$work/src/arbiter" --version)
    mkdir -p "$prefix/bin"
    install -S -m 755 "$work/src/arbiter" "$bin"
    printf 'Installed %s at %s\n' "$version" "$bin"

    if [ -n "$hooks" ]; then
        if [ "$hooks" = all ]; then
            "$bin" hook install
        else
            # Preflight all selections before applying any of them.
            for agent in $hooks; do "$bin" hook status "$agent" >/dev/null; done
            for agent in $hooks; do "$bin" hook install "$agent"; done
        fi
        printf '%s\n' 'Restart the selected agents to load the hooks.'
    else
        printf 'Agent settings unchanged. To add hooks later, run arbiter hook install.\n'
    fi
    case ":${PATH:-}:" in
        *:"$prefix/bin":*) ;;
        *) printf 'Add %s/bin to your PATH to run arbiter by name.\n' "$prefix" ;;
    esac
}

main "$@"
