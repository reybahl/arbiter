// Keep the target tied to the executable on disk, never PATH, the caller's
// checkout, or a stray PREFIX. No hook installation or daemon restart here.
static int update_binary(bool check) {
    char exe[PATH_MAX];
    if (proc_pidpath(getpid(),exe,sizeof exe)<=0) DIE("executable");
    const char suffix[]="/bin/arbiter";
    size_t len=strlen(exe);
    if (strstr(exe,"/Cellar/")) {
        fprintf(stderr,"This copy is managed by Homebrew. Use brew upgrade arbiter.\n");
        return 1;
    }
    if (len<sizeof suffix || strcmp(exe+len-(sizeof suffix-1),suffix)) {
        fprintf(stderr,"Run arbiter update from an installed bin/arbiter. To update a checkout, use git pull --ff-only and make install.\n");
        return 1;
    }
    // Fixed script with positional arguments. Fetch and build one snapshot
    // before touching the running executable. install -S swaps it atomically.
    static const char script[] =
        "set -eu\n"
        "unset CDPATH MAKEFLAGS MFLAGS MAKEFILES GNUMAKEFLAGS\n"
        "work=$(mktemp -d \"${TMPDIR:-/tmp}/arbiter-update.XXXXXXXX\")\n"
        "trap 'rm -r \"$work\"' EXIT\n"
        "trap 'exit 1' HUP INT TERM\n"
        "ref=${ARBITER_VERSION:-latest}\n"
        "case $ref in\n"
        "  latest) url=https://github.com/reybahl/arbiter/releases/latest/download/arbiter-source.tar.gz ;;\n"
        "  main) url=https://codeload.github.com/reybahl/arbiter/tar.gz/refs/heads/main ;;\n"
        "  *) printf '%s\\n' \"$ref\" | grep -Eq '^v[0-9]+\\.[0-9]+\\.[0-9]+$' || { echo 'ARBITER_VERSION must be latest, main, or vMAJOR.MINOR.PATCH.' >&2; exit 1; }\n"
        "     url=https://github.com/reybahl/arbiter/releases/download/$ref/arbiter-source.tar.gz ;;\n"
        "esac\n"
        "printf 'Checking reybahl/arbiter (%s)…\\n' \"$ref\"\n"
        "curl -qfsSL --proto '=https' --connect-timeout 10 --max-time 90 "
        "\"$url\" -o \"$work/source.tar.gz\"\n"
        "mkdir \"$work/src\"\n"
        "tar -xzf \"$work/source.tar.gz\" -C \"$work/src\" --strip-components 1\n"
        "make -s -C \"$work/src\" arbiter </dev/null\n"
        "new=$work/src/arbiter\n"
        "version=$(\"$new\" --version)\n"
        "case $version in 'arbiter '*) ;; *) echo 'Invalid build' >&2; exit 1;; esac\n"
        "case $ref in v*) [ \"$version\" = \"arbiter ${ref#v}\" ] || { echo 'Downloaded source does not match the requested version.' >&2; exit 1; } ;; esac\n"
        "if cmp -s \"$new\" \"$1\"; then\n"
        "  printf 'Already up to date (%s).\\n' \"$version\"\n"
        "elif [ \"$2\" = check ]; then\n"
        "  printf 'Different build available: %s. Run arbiter update to install.\\n' \"$version\"\n"
        "else\n"
        "  install -S -m 755 \"$new\" \"$1\"\n"
        "  printf 'Updated %s to %s. Hooks and profiles unchanged.\\n' \"$1\" \"$version\"\n"
        "fi\n";
    execl("/bin/sh","sh","-c",script,"arbiter-update",exe,check?"check":"apply",(char *)NULL);
    DIE("update");
}
