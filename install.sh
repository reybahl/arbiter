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

main() {
    hooks=
    case ${1:-} in
        -h|--help)
            printf '%s\n' 'Usage: ./install.sh [--hooks [claude|codex|opencode|all]]' \
                'Set PREFIX to change the install directory (default $HOME/.local).' \
                'Without --hooks, no agent settings are changed.'
            return ;;
        --hooks)
            hooks=${2:-all}
            case "$hooks" in claude|codex|opencode|all) ;; *) fail "Unknown agent: $hooks" ;; esac
            [ "$#" -le 2 ] || fail 'Too many arguments. Try --help.' ;;
        '') [ "$#" -eq 0 ] || fail 'Empty argument. Try --help.' ;;
        *) fail "Unknown option: $1. Try --help." ;;
    esac
    prefix=${PREFIX:-"$HOME/.local"}
    case "$prefix" in /*) ;; *) fail 'PREFIX must be an absolute path.' ;; esac
    [ "$(uname -s)" = Darwin ] || fail 'macOS is required.'
    xcrun --find clang >/dev/null 2>&1 || fail 'Install Apple Command Line Tools with xcode-select --install.'
    bin="$prefix/bin/arbiter"
    [ ! -d "$bin" ] && [ ! -L "$bin" ] || fail "Refusing to replace a directory or symlink at $bin."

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
            "$bin" hook install "$hooks"
        fi
        printf '%s\n' 'Restart the selected agents to load the hooks.'
    else
        printf 'Optional agent setup: %s hook install\n' "$bin"
    fi
    case ":${PATH:-}:" in
        *:"$prefix/bin":*) ;;
        *) printf 'Add %s/bin to your PATH to run arbiter by name.\n' "$prefix" ;;
    esac
}

main "$@"
